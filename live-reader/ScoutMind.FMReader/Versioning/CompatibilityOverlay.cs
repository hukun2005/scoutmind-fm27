using System.Text.Json;
using ScoutMind.Contracts;

namespace ScoutMind.FMReader.Versioning;

/// <summary>
/// 一条运行期兼容登记：由 <c>validate-build</c> 在本机真实验证通过后写入。
/// </summary>
/// <param name="Build">Steam 构建号。</param>
/// <param name="AppId">Steam AppId。</param>
/// <param name="Layout">验证时使用的布局名。</param>
/// <param name="PluginVersion">本机观测到的插件版本。</param>
/// <param name="Status">只有 <c>verified</c> 会被闸门放行。</param>
/// <param name="VerifiedFields">本次重新验证通过的闸门字段。</param>
/// <param name="ReaderVersion">执行验证的读取器版本。</param>
/// <param name="ValidationRulesVersion">验证规则版本；规则升级后旧结论需要重验。</param>
/// <param name="VerifiedAt">验证时间（ISO-8601）。</param>
/// <param name="Evidence">验证证据摘要。</param>
/// <param name="Note">说明。</param>
public sealed record OverlayEntry(
    string Build,
    string AppId,
    string Layout,
    string PluginVersion,
    string Status,
    IReadOnlyList<string> VerifiedFields,
    string ReaderVersion,
    string ValidationRulesVersion,
    string? VerifiedAt,
    IReadOnlyList<string> Evidence,
    string Note);

/// <summary>
/// 运行期兼容覆盖清单：<c>compatibility-overlay.json</c>。
///
/// 静态清单（嵌入资源）只放经过人工核对的构建；本机自动验证的新构建写入这个文件，
/// 让 <see cref="VersionGate"/>、<see cref="CompatibilityRegistry"/> 与 <see cref="Layouts.LayoutResolver"/>
/// 在**同一个进程/同一次扫描**里得到一致结论。文件写入是原子的（临时文件 + 替换）。
/// </summary>
public static class CompatibilityOverlay
{
    /// <summary>覆盖清单路径的环境变量；后端启动读取器时设置。</summary>
    public const string EnvironmentVariable = "SCOUTMIND_COMPAT_OVERLAY";

    private static readonly object Gate = new();
    private static string? _cachedKey;
    private static IReadOnlyList<OverlayEntry> _cached = Array.Empty<OverlayEntry>();

    /// <summary>覆盖清单路径；未配置时落在当前用户的本地应用数据目录。</summary>
    public static string Path
    {
        get
        {
            var configured = Environment.GetEnvironmentVariable(EnvironmentVariable);
            if (!string.IsNullOrWhiteSpace(configured))
            {
                return configured.Trim();
            }

            var root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrWhiteSpace(root))
            {
                root = System.IO.Path.GetTempPath();
            }

            return System.IO.Path.Combine(root, "ScoutMind", "compatibility-overlay.json");
        }
    }

    /// <summary>读取覆盖清单；文件缺失或损坏时返回空列表（绝不会因此放行构建）。</summary>
    /// <returns>覆盖条目。</returns>
    public static IReadOnlyList<OverlayEntry> Load()
    {
        var path = Path;
        string? key;
        try
        {
            var info = new FileInfo(path);
            key = info.Exists ? $"{path}|{info.LastWriteTimeUtc.Ticks}|{info.Length}" : $"{path}|missing";
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            key = $"{path}|error";
        }

        lock (Gate)
        {
            if (string.Equals(key, _cachedKey, StringComparison.Ordinal))
            {
                return _cached;
            }
        }

        IReadOnlyList<OverlayEntry> entries;
        try
        {
            entries = File.Exists(path) ? Parse(File.ReadAllText(path)) : Array.Empty<OverlayEntry>();
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            entries = Array.Empty<OverlayEntry>();
        }

        lock (Gate)
        {
            _cachedKey = key;
            _cached = entries;
        }

        return entries;
    }

    /// <summary>查询一个构建的运行期登记。</summary>
    /// <param name="build">构建号。</param>
    /// <returns>条目；不存在时为 <c>null</c>。</returns>
    public static OverlayEntry? For(string? build) =>
        string.IsNullOrWhiteSpace(build)
            ? null
            : Load().FirstOrDefault(item => string.Equals(item.Build, build, StringComparison.Ordinal));

    /// <summary>该构建是否已在运行期通过验证。</summary>
    /// <param name="build">构建号。</param>
    /// <returns>通过时为 <c>true</c>。</returns>
    public static bool IsRuntimeVerified(string? build) =>
        For(build) is { Status: "verified" };

    /// <summary>运行期登记里该构建对应的布局名。</summary>
    /// <param name="build">构建号。</param>
    /// <param name="layout">布局名。</param>
    /// <returns>存在时返回 <c>true</c>。</returns>
    public static bool TryResolveLayout(string? build, out string? layout)
    {
        var entry = For(build);
        // 只有 verified 条目才能用于解析布局；candidate 不得影响正式扫描。
        layout = entry is { Status: "verified" } ? entry.Layout : null;
        return !string.IsNullOrWhiteSpace(layout);
    }

    /// <summary>把运行期登记转换成闸门条目（只含 verified）。</summary>
    /// <returns>闸门条目。</returns>
    public static IReadOnlyList<BuildEntry> VerifiedGateEntries() =>
        Load()
            .Where(item => item.Status == "verified")
            .Select(item => new BuildEntry(
                Layout: item.Layout,
                AppId: item.AppId,
                Build: item.Build,
                PluginVersion: item.PluginVersion,
                Status: BuildStatus.Verified,
                Note: item.Note,
                Evidence: item.Evidence))
            .ToList();

    /// <summary>把运行期登记转换成字段注册表条目（只含 verified）。</summary>
    /// <returns>注册表条目。</returns>
    public static IReadOnlyList<BuildRegistration> VerifiedRegistrations() =>
        Load()
            .Where(item => item.Status == "verified")
            .Select(item => new BuildRegistration(
                Build: item.Build,
                Layout: item.Layout,
                Status: BuildStatus.Verified,
                PluginVersion: item.PluginVersion,
                VerifiedFields: item.VerifiedFields,
                Evidence: item.Evidence,
                Note: item.Note))
            .ToList();

    /// <summary>写入（或替换）一条登记；原子替换，避免读到半个文件。</summary>
    /// <param name="entry">登记。</param>
    public static void WriteEntry(OverlayEntry entry)
    {
        ArgumentNullException.ThrowIfNull(entry);
        var path = Path;
        var directory = System.IO.Path.GetDirectoryName(path);
        if (!string.IsNullOrWhiteSpace(directory))
        {
            Directory.CreateDirectory(directory);
        }

        var entries = Load()
            .Where(item => !string.Equals(item.Build, entry.Build, StringComparison.Ordinal))
            .Append(entry)
            .OrderBy(item => item.Build, StringComparer.Ordinal)
            .ToList();

        var document = new
        {
            schemaVersion = 1,
            entries,
        };
        var json = JsonSerializer.Serialize(document, ScoutMindJson.Options);
        var temporary = $"{path}.{Guid.NewGuid():N}.tmp";
        File.WriteAllText(temporary, json);
        File.Move(temporary, path, overwrite: true);

        lock (Gate)
        {
            // 让下一次 Load 重新读文件。
            _cachedKey = null;
        }
    }

    /// <summary>解析覆盖清单 JSON。</summary>
    /// <param name="json">JSON 文本。</param>
    /// <returns>条目。</returns>
    public static IReadOnlyList<OverlayEntry> Parse(string json)
    {
        using var document = JsonDocument.Parse(json);
        if (!document.RootElement.TryGetProperty("entries", out var entries)
            || entries.ValueKind != JsonValueKind.Array)
        {
            return Array.Empty<OverlayEntry>();
        }

        var result = new List<OverlayEntry>();
        foreach (var item in entries.EnumerateArray())
        {
            var build = ReadString(item, "build");
            var layout = ReadString(item, "layout");
            if (string.IsNullOrWhiteSpace(build) || string.IsNullOrWhiteSpace(layout))
            {
                continue;
            }

            result.Add(new OverlayEntry(
                Build: build,
                AppId: ReadString(item, "appId") ?? ReadString(item, "app_id") ?? string.Empty,
                Layout: layout,
                PluginVersion: ReadString(item, "pluginVersion") ?? ReadString(item, "plugin_version") ?? string.Empty,
                Status: (ReadString(item, "status") ?? "candidate").ToLowerInvariant(),
                VerifiedFields: ReadArray(item, "verifiedFields", "verified_fields"),
                ReaderVersion: ReadString(item, "readerVersion") ?? ReadString(item, "reader_version") ?? string.Empty,
                ValidationRulesVersion: ReadString(item, "validationRulesVersion")
                    ?? ReadString(item, "validation_rules_version") ?? string.Empty,
                VerifiedAt: ReadString(item, "verifiedAt") ?? ReadString(item, "verified_at"),
                Evidence: ReadArray(item, "evidence"),
                Note: ReadString(item, "note") ?? string.Empty));
        }

        return result;
    }

    private static string? ReadString(JsonElement element, string name) =>
        element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString()
            : null;

    private static IReadOnlyList<string> ReadArray(JsonElement element, params string[] names)
    {
        foreach (var name in names)
        {
            if (!element.TryGetProperty(name, out var value) || value.ValueKind != JsonValueKind.Array)
            {
                continue;
            }

            return value.EnumerateArray()
                .Where(item => item.ValueKind == JsonValueKind.String)
                .Select(item => item.GetString()!)
                .ToList();
        }

        return Array.Empty<string>();
    }
}
