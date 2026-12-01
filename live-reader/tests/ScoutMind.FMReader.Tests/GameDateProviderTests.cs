using ScoutMind.FMReader.Discovery.GameDate;

namespace ScoutMind.FMReader.Tests;

/// <summary>V4.3.6 Phase 1：多来源游戏日期融合、界面 OCR 一致性、纯日期类型。</summary>
internal static class GameDateProviderTests
{
    private static GameDateContext Context(bool ocr = true, DateOnly? operatorDate = null) =>
        new(
            ProcessId: 4242,
            GameVersion: "26620374",
            PluginVersion: "27.1.0+2505117",
            MaxScanBytes: 0,
            EnableScreenOcr: ocr,
            OperatorVisibleDate: operatorDate,
            StatePath: null,
            EnableMemoryScan: false);

    private sealed class FakeScreenSource : IScreenDateSource
    {
        private readonly Queue<ScreenDateReading> _readings;
        public int Calls { get; private set; }

        public FakeScreenSource(params ScreenDateReading[] readings)
        {
            _readings = new Queue<ScreenDateReading>(readings);
        }

        public Task<ScreenDateReading> ReadAsync(CancellationToken cancellationToken)
        {
            Calls++;
            cancellationToken.ThrowIfCancellationRequested();
            var reading = _readings.Count > 0
                ? _readings.Dequeue()
                : new ScreenDateReading(null, Array.Empty<string>(), string.Empty, "没有更多读数。",
                    DateTimeOffset.UtcNow, "en-US");
            return Task.FromResult(reading);
        }
    }

    private static ScreenDateReading Reading(string? date, params string[] all) =>
        new(
            date is null ? null : DateOnly.ParseExact(date, "yyyy-MM-dd"),
            all,
            "24 Aug 2027",
            null,
            DateTimeOffset.UtcNow,
            "en-US");

    private static ScreenDateProvider Screen(IScreenDateSource source) =>
        new(source, null, TimeSpan.Zero);

    private static GameDateProvider Provider(IScreenDateSource source) =>
        new(new MemoryDateProvider(), Screen(source), new SaveFileDateProvider());

    public static void Run(TestHarness harness)
    {
        harness.Run("游戏日期：连续三次界面读数一致才采信", () =>
        {
            var source = new FakeScreenSource(
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"));
            var resolution = Provider(source).ResolveAsync(Context(), CancellationToken.None).GetAwaiter().GetResult();

            TestHarness.True(resolution.IsVerified, "三次一致必须采信");
            TestHarness.Equal("2027-08-24", resolution.IsoDate, "日期必须原样输出");
            TestHarness.Equal("screen_ocr", resolution.Source, "来源必须是界面 OCR");
            TestHarness.Equal(GameDateResolution.StatusVerified, resolution.StatusText, "状态必须是 verified");
            TestHarness.Equal(3, source.Calls, "必须读取三次");
            TestHarness.True(resolution.GameDate is not null, "游戏日期必须是纯 DateOnly");
        });

        harness.Run("游戏日期：界面读数不一致时不得采信", () =>
        {
            var source = new FakeScreenSource(
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-25", "2027-08-25"),
                Reading("2027-08-26", "2027-08-26"));
            var resolution = Provider(source).ResolveAsync(Context(), CancellationToken.None).GetAwaiter().GetResult();

            TestHarness.True(!resolution.IsVerified, "读数不一致不得采信");
            TestHarness.Equal<string?>(null, resolution.IsoDate, "不得猜测日期");
            TestHarness.Equal(GameDateResolution.StatusUnavailable, resolution.StatusText, "必须是不可用");
        });

        harness.Run("游戏日期：整屏出现多个日期时不采信单次读数", () =>
        {
            var source = new FakeScreenSource(
                Reading(null, "2027-08-24", "2027-09-01"),
                Reading(null, "2027-08-24", "2027-09-01"),
                Reading(null, "2027-08-24", "2027-09-01"));
            var resolution = Provider(source).ResolveAsync(Context(), CancellationToken.None).GetAwaiter().GetResult();

            TestHarness.True(!resolution.IsVerified, "多个日期不得采信");
            TestHarness.Equal<string?>(null, resolution.IsoDate, "不得猜测哪一个是世界日期");
        });

        harness.Run("游戏日期：未启用 OCR 时完全不读取界面", () =>
        {
            var source = new FakeScreenSource(
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"));
            var resolution = Provider(source).ResolveAsync(Context(ocr: false), CancellationToken.None)
                .GetAwaiter().GetResult();

            TestHarness.Equal(0, source.Calls, "未启用时不得截屏");
            TestHarness.True(!resolution.IsVerified, "未启用 OCR 且无人工确认时必须未验证");
        });

        harness.Run("游戏日期：人工确认与界面 OCR 一致时通过", () =>
        {
            var source = new FakeScreenSource(
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"));
            var resolution = Provider(source)
                .ResolveAsync(Context(operatorDate: new DateOnly(2027, 8, 24)), CancellationToken.None)
                .GetAwaiter().GetResult();

            TestHarness.True(resolution.IsVerified, "两个来源一致必须通过");
            TestHarness.Equal("2027-08-24", resolution.IsoDate, "日期必须一致");
            TestHarness.True(
                resolution.Candidates.Any(item => item.Source == "operator_visible_date"),
                "人工确认必须保留为候选证据");
        });

        harness.Run("游戏日期：人工确认与界面 OCR 冲突时报 DATE_SOURCE_CONFLICT", () =>
        {
            var source = new FakeScreenSource(
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"),
                Reading("2027-08-24", "2027-08-24"));
            var resolution = Provider(source)
                .ResolveAsync(Context(operatorDate: new DateOnly(2027, 8, 25)), CancellationToken.None)
                .GetAwaiter().GetResult();

            TestHarness.Equal(GameDateResolution.StatusConflict, resolution.StatusText, "必须报告来源冲突");
            TestHarness.Equal(GameDateVerificationStatus.Conflict, resolution.Status, "状态必须是 Conflict");
            TestHarness.Equal<string?>(null, resolution.IsoDate, "冲突时不得自动选择日期");
            TestHarness.Equal(2, resolution.ConflictDates.Count, "必须记录两个冲突日期");
        });

        harness.Run("游戏日期：OCR 文本解析支持英文/ISO/中文/日优先格式", () =>
        {
            var dates = WindowsScreenOcrSource.ExtractDates(
                "Saturday 24 Aug 2027\n2027-08-25\n2027年8月26日\n27/08/2027");
            TestHarness.Equal(4, dates.Count, "四种格式都必须解析");
            TestHarness.True(dates.Contains(new DateOnly(2027, 8, 24)), "英文月份必须解析");
            TestHarness.True(dates.Contains(new DateOnly(2027, 8, 25)), "ISO 必须解析");
            TestHarness.True(dates.Contains(new DateOnly(2027, 8, 26)), "中文日期必须解析");
            TestHarness.True(dates.Contains(new DateOnly(2027, 8, 27)), "日优先必须解析");
        });

        harness.Run("游戏日期：真实 FM27 简体中文 OCR 文本格式可解析", () =>
        {
            // 真实 OCR 输出：每个汉字之间有空格，日期分隔符被识别成“一”。
            var dates = WindowsScreenOcrSource.ExtractDates("周 二 2027 一 8 一 24 09 ： 00 西 汉 姆 联");
            TestHarness.Equal(1, dates.Count, "必须从真实 OCR 文本中解析出唯一日期");
            TestHarness.Equal(new DateOnly(2027, 8, 24), dates[0], "必须解析为 2027-08-24（时间 09:00 不得混入）");
        });

        harness.Run("游戏日期：非法日期与超范围年份直接丢弃", () =>
        {
            var dates = WindowsScreenOcrSource.ExtractDates("2027-02-30\n1899-01-01\n2061-01-01\n2028-02-29");
            TestHarness.Equal(1, dates.Count, "只保留合法且在范围内的日期");
            TestHarness.Equal(new DateOnly(2028, 2, 29), dates[0], "闰日必须保留");
        });

        harness.Run("游戏日期：证据使用 ISO YYYY-MM-DD，不含时间与时区", () =>
        {
            var evidence = new GameDateEvidence(
                new DateOnly(2027, 8, 24),
                "screen_ocr",
                "screen_ocr_consistent",
                GameDateVerificationStatus.Verified,
                DateTimeOffset.UtcNow,
                "26620374",
                null);
            TestHarness.Equal("2027-08-24", evidence.IsoDate, "必须输出纯日期文本");
            TestHarness.True(evidence.IsoDate.IndexOf('T') < 0, "日期文本不得包含时间");
        });
    }
}
