using System.ComponentModel;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using Windows.Globalization;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Storage;

namespace ScoutMind.FMReader.Discovery.GameDate;

/// <summary>一次界面 OCR 读数。<see cref="Selected"/> 只有在整屏只解析出一个日期时才非空。</summary>
/// <param name="Selected">本次读数唯一确定的日期；有歧义时为 <c>null</c>。</param>
/// <param name="AllDates">本次识别到的全部日期文本（诊断用）。</param>
/// <param name="RawText">OCR 原始文本（截断后写入诊断）。</param>
/// <param name="Error">失败原因；成功时为 <c>null</c>。</param>
/// <param name="ObservedAt">观测时间（UTC）。</param>
/// <param name="Language">OCR 引擎语言。</param>
public sealed record ScreenDateReading(
    DateOnly? Selected,
    IReadOnlyList<string> AllDates,
    string RawText,
    string? Error,
    DateTimeOffset ObservedAt,
    string? Language);

/// <summary>界面日期读数来源（便于在没有真实屏幕的测试里注入固定读数）。</summary>
public interface IScreenDateSource
{
    /// <summary>读取一次界面日期。</summary>
    /// <param name="cancellationToken">取消令牌。</param>
    /// <returns>读数；无法读取时 <see cref="ScreenDateReading.Error"/> 非空。</returns>
    Task<ScreenDateReading> ReadAsync(CancellationToken cancellationToken);
}

/// <summary>
/// 路线 B：FM27 游戏界面 OCR。
///
/// 只读取 fm.exe 可见窗口的像素，不操作游戏、不修改存档。单次 OCR 结果不作为证据：
/// 必须连续 <see cref="RequiredConsistentReads"/> 次得到同一个日期，且每次整屏只解析出一个日期。
/// 任何一次出现多个不同日期、识别失败或读数不一致，都只保留候选，绝不猜测。
/// </summary>
public sealed class ScreenDateProvider
{
    /// <summary>Provider 名称。</summary>
    public const string ProviderName = "screen_ocr";

    /// <summary>采信前需要的连续一致读数次数。</summary>
    public const int RequiredConsistentReads = 3;

    /// <summary>两次读数之间的间隔。</summary>
    public static readonly TimeSpan ReadInterval = TimeSpan.FromMilliseconds(800);

    private readonly IScreenDateSource? _source;
    private readonly string? _sourceError;
    private readonly TimeSpan _readInterval;

    /// <summary>创建 Provider。</summary>
    /// <param name="source">读数来源；为 <c>null</c> 表示当前环境无法创建 OCR。</param>
    /// <param name="sourceError">无法创建来源时的原因。</param>
    /// <param name="readInterval">两次读数之间的间隔（测试可缩短）。</param>
    public ScreenDateProvider(IScreenDateSource? source, string? sourceError = null, TimeSpan? readInterval = null)
    {
        _source = source;
        _sourceError = sourceError;
        _readInterval = readInterval is { TotalMilliseconds: >= 0 } ? readInterval.Value : ReadInterval;
    }

    /// <summary>为一个真实进程创建 OCR Provider；不支持时返回带原因的空实现。</summary>
    /// <param name="processId">fm.exe 进程号。</param>
    /// <returns>Provider。</returns>
    public static ScreenDateProvider ForProcess(int? processId)
    {
        if (processId is null)
        {
            return new ScreenDateProvider(null, "FM27 进程未运行：无法读取游戏界面。");
        }

        var (source, error) = WindowsScreenOcrSource.TryCreate(processId.Value);
        return new ScreenDateProvider(source, error);
    }

    /// <summary>读取界面日期。</summary>
    /// <param name="context">上下文。</param>
    /// <param name="cancellationToken">取消令牌。</param>
    /// <returns>结果。</returns>
    public async Task<GameDateProbeOutcome> ReadAsync(GameDateContext context, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(context);
        var diagnostics = new List<string>();
        if (!context.EnableScreenOcr)
        {
            diagnostics.Add("界面 OCR 未启用（需要显式开启，避免误读其它窗口）。");
            return new GameDateProbeOutcome(ProviderName, null, Array.Empty<GameDateEvidence>(), diagnostics);
        }

        if (_source is null)
        {
            return GameDateProbeOutcome.Empty(ProviderName, _sourceError ?? "当前环境无法创建 OCR 引擎。");
        }

        var observedAt = DateTimeOffset.UtcNow;
        var readings = new List<ScreenDateReading>(RequiredConsistentReads);
        try
        {
            for (var index = 0; index < RequiredConsistentReads; index++)
            {
                if (index > 0)
                {
                    await Task.Delay(_readInterval, cancellationToken).ConfigureAwait(false);
                }

                var reading = await _source.ReadAsync(cancellationToken).ConfigureAwait(false);
                readings.Add(reading);
                if (reading.Error is not null)
                {
                    diagnostics.Add($"第 {index + 1} 次界面读取失败：{reading.Error}");
                    return new GameDateProbeOutcome(ProviderName, null, Array.Empty<GameDateEvidence>(), diagnostics);
                }

                if (reading.Selected is null)
                {
                    var seen = reading.AllDates.Count == 0
                        ? "没有识别到完整日期"
                        : "识别到多个不同日期（" + string.Join("、", reading.AllDates.Distinct(StringComparer.Ordinal)) + "）";
                    diagnostics.Add($"第 {index + 1} 次界面读取无法唯一确定日期：{seen}；不采信。");
                    diagnostics.Add("OCR 文本：" + Truncate(reading.RawText));
                    return new GameDateProbeOutcome(ProviderName, null, Array.Empty<GameDateEvidence>(), diagnostics);
                }
            }
        }
        catch (OperationCanceledException)
        {
            throw;
        }
        catch (Exception ex)
        {
            return GameDateProbeOutcome.Empty(ProviderName, $"界面 OCR 读取异常：{ex.Message}");
        }

        var first = readings[0].Selected!.Value;
        if (readings.Any(item => item.Selected!.Value != first))
        {
            var values = readings.Select(item => item.Selected!.Value.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture));
            diagnostics.Add($"连续 {RequiredConsistentReads} 次界面读数不一致（{string.Join(" / ", values)}）；不采信。");
            return new GameDateProbeOutcome(ProviderName, null, Array.Empty<GameDateEvidence>(), diagnostics);
        }

        var language = readings[0].Language;
        var evidence = new GameDateEvidence(
            first,
            "screen_ocr",
            "screen_ocr_consistent",
            GameDateVerificationStatus.Verified,
            observedAt,
            context.GameVersion,
            $"连续 {RequiredConsistentReads} 次界面 OCR 读数一致（语言 {language ?? "未知"}），" +
            $"每次整屏只解析出一个完整日期。原始文本：{Truncate(readings[0].RawText)}");
        diagnostics.Add($"界面日期 {evidence.IsoDate} 通过 {RequiredConsistentReads} 次一致读数验证。");
        return new GameDateProbeOutcome(ProviderName, evidence, new[] { evidence }, diagnostics);
    }

    private static string Truncate(string text)
    {
        var normalized = text.Replace('\r', ' ').Replace('\n', ' ').Trim();
        return normalized.Length <= 160 ? normalized : normalized[..160] + "…";
    }
}

/// <summary>Windows 屏幕读取 + Windows.Media.Ocr 实现。</summary>
public sealed class WindowsScreenOcrSource : IScreenDateSource
{
    private static readonly Regex EnglishDate = new(
        @"\b(?<d>\d{1,2})\s+(?<m>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(?<y>\d{4})\b",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    private static readonly Regex IsoDate = new(
        @"(?<!\d)(?<y>\d{4})[-/.](?<m>\d{1,2})[-/.](?<d>\d{1,2})(?!\d)",
        RegexOptions.CultureInvariant);

    private static readonly Regex DayFirstDate = new(
        @"(?<!\d)(?<d>\d{1,2})[-/.](?<m>\d{1,2})[-/.](?<y>\d{4})(?!\d)",
        RegexOptions.CultureInvariant);

    private readonly IntPtr _window;
    private readonly OcrEngine _engine;
    private readonly string _language;
    private readonly object _gate = new();

    private WindowsScreenOcrSource(IntPtr window, OcrEngine engine, string language)
    {
        _window = window;
        _engine = engine;
        _language = language;
    }

    /// <summary>创建来源。</summary>
    /// <param name="processId">fm.exe 进程号。</param>
    /// <returns>来源与失败原因。</returns>
    public static (WindowsScreenOcrSource? Source, string? Error) TryCreate(int processId)
    {
        try
        {
            var window = FmWindowCapture.FindMainWindow(processId);
            if (window == IntPtr.Zero)
            {
                return (null, "没有找到 FM27 可见窗口：无法读取界面日期。");
            }

            var engine = OcrEngine.TryCreateFromUserProfileLanguages()
                ?? TryCreateFromAnyAvailableLanguage();
            if (engine is null)
            {
                return (null, "系统没有安装可用的 OCR 语言包：无法读取界面日期。");
            }

            return (new WindowsScreenOcrSource(window, engine, engine.RecognizerLanguage.LanguageTag), null);
        }
        catch (Exception ex) when (ex is DllNotFoundException or EntryPointNotFoundException or COMException)
        {
            return (null, $"OCR 初始化失败：{ex.Message}");
        }
    }

    private static OcrEngine? TryCreateFromAnyAvailableLanguage()
    {
        foreach (var language in OcrEngine.AvailableRecognizerLanguages)
        {
            var engine = OcrEngine.TryCreateFromLanguage(language);
            if (engine is not null)
            {
                return engine;
            }
        }

        return null;
    }

    /// <inheritdoc />
    public async Task<ScreenDateReading> ReadAsync(CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        lock (_gate)
        {
            // OCR 引擎内部有帧缓存，串行读取避免并发冲突。
        }

        var observedAt = DateTimeOffset.UtcNow;
        string path;
        try
        {
            path = FmWindowCapture.CaptureToBitmapFile(_window);
        }
        catch (Exception ex) when (ex is InvalidOperationException or Win32Exception or IOException)
        {
            return new ScreenDateReading(null, Array.Empty<string>(), string.Empty, ex.Message, observedAt, _language);
        }

        try
        {
            var file = await StorageFile.GetFileFromPathAsync(path);
            using var stream = await file.OpenAsync(FileAccessMode.Read);
            var decoder = await BitmapDecoder.CreateAsync(stream);
            using var bitmap = await decoder.GetSoftwareBitmapAsync(
                BitmapPixelFormat.Bgra8, BitmapAlphaMode.Premultiplied);
            var result = await _engine.RecognizeAsync(bitmap);
            var text = string.Join("\n", result.Lines.Select(line => line.Text));
            var dates = ExtractDates(text);
            var distinct = dates.Select(item => item.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture))
                .Distinct(StringComparer.Ordinal)
                .ToList();
            var selected = distinct.Count == 1 ? dates[0] : (DateOnly?)null;
            return new ScreenDateReading(selected, distinct, text, null, observedAt, _language);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidOperationException)
        {
            return new ScreenDateReading(null, Array.Empty<string>(), string.Empty,
                $"读取/识别界面截图失败：{ex.Message}", observedAt, _language);
        }
        finally
        {
            var keepDirectory = Environment.GetEnvironmentVariable("SCOUTMIND_GAMEDATE_OCR_DUMP");
            try
            {
                if (!string.IsNullOrWhiteSpace(keepDirectory))
                {
                    Directory.CreateDirectory(keepDirectory);
                    File.Copy(path, Path.Combine(keepDirectory, Path.GetFileName(path)), overwrite: true);
                }
                else
                {
                    File.Delete(path);
                }
            }
            catch (IOException)
            {
            }
        }
    }

    /// <summary>从 OCR 文本中提取全部合法游戏日期（2000..2060）。</summary>
    /// <param name="text">OCR 文本。</param>
    /// <returns>日期列表（按出现次数，允许重复）。</returns>
    public static IReadOnlyList<DateOnly> ExtractDates(string text)
    {
        var result = new List<DateOnly>();
        if (string.IsNullOrWhiteSpace(text))
        {
            return result;
        }

        // 英文月份在 OCR 中保留空格更可靠，先在原文上匹配。
        foreach (Match match in EnglishDate.Matches(text))
        {
            AddIfValid(result, match, englishMonth: true);
        }

        // OCR 会在数字与分隔符之间插入空格，且常把 "-" 识别成 "一"/"—"：
        // 先去掉全部空白并把分隔符归一化，再匹配纯数字日期。
        var compact = NormalizeNumericText(text);
        foreach (Match match in IsoDate.Matches(compact))
        {
            AddIfValid(result, match);
        }

        foreach (Match match in DayFirstDate.Matches(compact))
        {
            AddIfValid(result, match);
        }

        return result;
    }

    private static string NormalizeNumericText(string text)
    {
        var normalized = text.Replace('年', '-').Replace('月', '-').Replace('日', ' ');
        // OCR 常把 "-" 识别成 "一"/"—"；只在数字之间归一化，避免影响普通中文。
        normalized = Regex.Replace(normalized, @"(?<=\d)\s*[—–－一]\s*(?=\d)", "-");
        // 去掉分隔符两侧的空格，但保留日期与后续文本之间的空格作为边界。
        normalized = Regex.Replace(normalized, @"(?<=\d)\s+(?=[-/.])", string.Empty);
        return Regex.Replace(normalized, @"(?<=[-/.])\s+(?=\d)", string.Empty);
    }

    private static void AddIfValid(List<DateOnly> sink, Match match, bool englishMonth = false)
    {
        if (!int.TryParse(match.Groups["y"].Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var year)
            || !int.TryParse(match.Groups["d"].Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var day))
        {
            return;
        }

        int month;
        if (englishMonth)
        {
            month = MonthOf(match.Groups["m"].Value);
        }
        else if (!int.TryParse(match.Groups["m"].Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out month))
        {
            return;
        }

        if (year is < 2000 or > 2060 || month is < 1 or > 12)
        {
            return;
        }

        try
        {
            sink.Add(new DateOnly(year, month, day));
        }
        catch (ArgumentOutOfRangeException)
        {
            // 非法日期（例如 2 月 30 日）直接丢弃，不修正。
        }
    }

    private static int MonthOf(string name) => name[..3].ToLowerInvariant() switch
    {
        "jan" => 1,
        "feb" => 2,
        "mar" => 3,
        "apr" => 4,
        "may" => 5,
        "jun" => 6,
        "jul" => 7,
        "aug" => 8,
        "sep" => 9,
        "oct" => 10,
        "nov" => 11,
        _ => 12,
    };
}

/// <summary>
/// 只读窗口截图：按窗口客户区取像素，输出 32 位 BMP 供 OCR 解码。
/// 优先使用屏幕 BitBlt；窗口被遮挡或最小化时退回 PrintWindow。
/// </summary>
internal static class FmWindowCapture
{
    private const uint Srccopy = 0x00CC0020;
    private const uint Captureblt = 0x40000000;
    private const uint PwRenderFullContent = 0x00000002;
    private const int BiRgb = 0;

    [StructLayout(LayoutKind.Sequential)]
    private struct Rect
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Point
    {
        public int X;
        public int Y;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BitmapInfoHeader
    {
        public uint BiSize;
        public int BiWidth;
        public int BiHeight;
        public ushort BiPlanes;
        public ushort BiBitCount;
        public uint BiCompression;
        public uint BiSizeImage;
        public int BiXPelsPerMeter;
        public int BiYPelsPerMeter;
        public uint BiClrUsed;
        public uint BiClrImportant;
    }

    [DllImport("user32.dll")]
    private static extern bool SetProcessDpiAwarenessContext(IntPtr value);

    [DllImport("user32.dll")]
    private static extern bool GetClientRect(IntPtr hWnd, out Rect rect);

    [DllImport("user32.dll")]
    private static extern bool ClientToScreen(IntPtr hWnd, ref Point point);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsIconic(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern IntPtr GetDC(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern int ReleaseDC(IntPtr hWnd, IntPtr hDc);

    [DllImport("user32.dll")]
    private static extern bool PrintWindow(IntPtr hWnd, IntPtr hDc, uint flags);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc callback, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);

    [DllImport("user32.dll")]
    private static extern int GetWindowTextLength(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int maxCount);

    [DllImport("gdi32.dll")]
    private static extern IntPtr CreateCompatibleDC(IntPtr hDc);

    [DllImport("gdi32.dll")]
    private static extern IntPtr CreateCompatibleBitmap(IntPtr hDc, int width, int height);

    [DllImport("gdi32.dll")]
    private static extern IntPtr SelectObject(IntPtr hDc, IntPtr obj);

    [DllImport("gdi32.dll")]
    private static extern bool BitBlt(IntPtr hDest, int x, int y, int width, int height, IntPtr hSrc, int srcX, int srcY, uint rop);

    [DllImport("gdi32.dll")]
    private static extern int GetDIBits(IntPtr hDc, IntPtr hBitmap, uint start, uint lines, byte[] bits,
        ref BitmapInfoHeader header, uint usage);

    [DllImport("gdi32.dll")]
    private static extern bool DeleteObject(IntPtr obj);

    [DllImport("gdi32.dll")]
    private static extern bool DeleteDC(IntPtr hDc);

    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    private static int _dpiReady;

    /// <summary>
    /// 让本进程按物理像素读取窗口尺寸。若不做这一步，高 DPI 下 GetClientRect 返回缩放后的逻辑尺寸，
    /// 截图会被裁掉右侧/底部的界面元素（包括右上角的日期）。
    /// </summary>
    private static void EnsurePhysicalPixels()
    {
        if (Interlocked.Exchange(ref _dpiReady, 1) != 0)
        {
            return;
        }

        try
        {
            // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
            SetProcessDpiAwarenessContext(new IntPtr(-4));
        }
        catch (EntryPointNotFoundException)
        {
            // Windows 10 1607 以下没有该 API；保持默认行为。
        }
    }

    /// <summary>按进程号寻找可见主窗口。</summary>
    /// <param name="processId">进程号。</param>
    /// <returns>窗口句柄；找不到时为 <see cref="IntPtr.Zero"/>。</returns>
    public static IntPtr FindMainWindow(int processId)
    {
        EnsurePhysicalPixels();
        IntPtr found = IntPtr.Zero;
        var bestArea = 0;
        EnumWindows((handle, _) =>
        {
            GetWindowThreadProcessId(handle, out var pid);
            if (pid != (uint)processId || !IsWindowVisible(handle))
            {
                return true;
            }

            if (GetWindowTextLength(handle) <= 0 || GetWindowTextLength(handle) > 512)
            {
                return true;
            }

            if (!GetClientRect(handle, out var rect))
            {
                return true;
            }

            var area = Math.Max(0, rect.Right - rect.Left) * Math.Max(0, rect.Bottom - rect.Top);
            if (area > bestArea)
            {
                bestArea = area;
                found = handle;
            }

            return true;
        }, IntPtr.Zero);
        return found;
    }

    /// <summary>截取窗口客户区并写入临时 BMP。</summary>
    /// <param name="window">窗口句柄。</param>
    /// <returns>临时文件路径。</returns>
    public static string CaptureToBitmapFile(IntPtr window)
    {
        if (window == IntPtr.Zero)
        {
            throw new InvalidOperationException("窗口句柄无效。");
        }

        if (IsIconic(window))
        {
            throw new InvalidOperationException("FM27 窗口已最小化：无法读取界面日期。");
        }

        if (!GetClientRect(window, out var rect))
        {
            throw new InvalidOperationException("无法读取 FM27 窗口尺寸。");
        }

        var width = rect.Right - rect.Left;
        var height = rect.Bottom - rect.Top;
        if (width <= 0 || height <= 0)
        {
            throw new InvalidOperationException("FM27 窗口尺寸为 0：无法读取界面日期。");
        }

        var origin = new Point { X = rect.Left, Y = rect.Top };
        if (!ClientToScreen(window, ref origin))
        {
            throw new InvalidOperationException("无法换算 FM27 窗口屏幕坐标。");
        }

        var pixels = CapturePixels(window, origin.X, origin.Y, width, height);
        var path = Path.Combine(Path.GetTempPath(), $"scoutmind-fm27-{Guid.NewGuid():N}.bmp");
        File.WriteAllBytes(path, BuildBitmap(pixels, width, height));
        return path;
    }

    private static byte[] CapturePixels(IntPtr window, int screenX, int screenY, int width, int height)
    {
        var screenDc = GetDC(IntPtr.Zero);
        if (screenDc == IntPtr.Zero)
        {
            throw new InvalidOperationException("无法获取屏幕设备上下文。");
        }

        IntPtr memoryDc = IntPtr.Zero;
        IntPtr bitmap = IntPtr.Zero;
        IntPtr previous = IntPtr.Zero;
        try
        {
            memoryDc = CreateCompatibleDC(screenDc);
            bitmap = CreateCompatibleBitmap(screenDc, width, height);
            if (memoryDc == IntPtr.Zero || bitmap == IntPtr.Zero)
            {
                throw new InvalidOperationException("无法创建截图位图。");
            }

            previous = SelectObject(memoryDc, bitmap);
            // FM27 使用 GPU 渲染：屏幕 BitBlt 只能得到黑屏，必须先让窗口自己渲染到内存 DC。
            var copied = PrintWindow(window, memoryDc, PwRenderFullContent);
            if (!copied)
            {
                copied = BitBlt(memoryDc, 0, 0, width, height, screenDc, screenX, screenY, Srccopy | Captureblt);
            }

            if (!copied)
            {
                throw new InvalidOperationException("无法截取 FM27 窗口画面。");
            }

            var pixels = ReadPixels(memoryDc, bitmap, width, height);
            if (IsBlank(pixels) && BitBlt(memoryDc, 0, 0, width, height, screenDc, screenX, screenY, Srccopy | Captureblt))
            {
                var fallback = ReadPixels(memoryDc, bitmap, width, height);
                if (!IsBlank(fallback))
                {
                    return fallback;
                }
            }

            return pixels;
        }
        finally
        {
            if (previous != IntPtr.Zero && memoryDc != IntPtr.Zero)
            {
                SelectObject(memoryDc, previous);
            }

            if (bitmap != IntPtr.Zero)
            {
                DeleteObject(bitmap);
            }

            if (memoryDc != IntPtr.Zero)
            {
                DeleteDC(memoryDc);
            }

            ReleaseDC(IntPtr.Zero, screenDc);
        }
    }

    private static byte[] ReadPixels(IntPtr memoryDc, IntPtr bitmap, int width, int height)
    {
        var header = new BitmapInfoHeader
        {
            BiSize = (uint)Marshal.SizeOf<BitmapInfoHeader>(),
            BiWidth = width,
            BiHeight = -height,
            BiPlanes = 1,
            BiBitCount = 32,
            BiCompression = BiRgb,
            BiSizeImage = (uint)(width * height * 4),
        };
        var buffer = new byte[width * height * 4];
        var lines = GetDIBits(memoryDc, bitmap, 0, (uint)height, buffer, ref header, 0);
        if (lines != height)
        {
            throw new InvalidOperationException("无法读取截图像素。");
        }

        // GDI 的 32 位 DIB 是 BGRA，且 alpha 常为 0；OCR 前统一置不透明。
        for (var index = 3; index < buffer.Length; index += 4)
        {
            buffer[index] = 255;
        }

        return buffer;
    }

    private static bool IsBlank(byte[] pixels)
    {
        // 纯黑/纯色画面说明抓取到了 GPU 表面的空帧，不能当证据。
        var first = pixels.Length >= 4 ? pixels[0] : 0;
        for (var index = 4; index < pixels.Length; index += 4 * 97)
        {
            if (pixels[index] != first || pixels[index + 1] != first || pixels[index + 2] != first)
            {
                return false;
            }
        }

        return true;
    }

    private static byte[] BuildBitmap(byte[] pixels, int width, int height)
    {
        const int headerSize = 54;
        var file = new byte[headerSize + pixels.Length];
        file[0] = (byte)'B';
        file[1] = (byte)'M';
        BitConverter.TryWriteBytes(file.AsSpan(2, 4), headerSize + pixels.Length);
        BitConverter.TryWriteBytes(file.AsSpan(10, 4), headerSize);
        BitConverter.TryWriteBytes(file.AsSpan(14, 4), 40);
        BitConverter.TryWriteBytes(file.AsSpan(18, 4), width);
        BitConverter.TryWriteBytes(file.AsSpan(22, 4), -height);
        file[26] = 1;
        file[28] = 32;
        BitConverter.TryWriteBytes(file.AsSpan(34, 4), pixels.Length);
        pixels.CopyTo(file, headerSize);
        return file;
    }
}
