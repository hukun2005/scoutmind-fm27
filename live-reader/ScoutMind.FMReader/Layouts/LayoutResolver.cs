using ScoutMind.FMReader.Versioning;

namespace ScoutMind.FMReader.Layouts;

/// <summary>
/// 构建号 → 布局。解析顺序：显式注册表（本文件）→ 插件主次版本兜底 → 未知（返回 <c>null</c>）。
///
/// 关键规则：**构建号优先于版本号**。同一 FM 版本的不同 Steam 构建可能改变布局，因此只有登记过的构建
/// 才能拿到布局；未登记的构建一律 <c>null</c>，由调用方拒绝扫描。
/// </summary>
public sealed class LayoutResolver
{
    private static readonly Dictionary<string, Func<ILayout>> KnownBuilds = new(StringComparer.Ordinal)
    {
        // FM27 27.0：上游钉过的布局。ScoutMind 尚未在本机 27.0 上核对，因此状态是 Verified（上游证据）。
        ["26577676"] = static () => new FM27_0_Layout(),
        // 本机 Steam 构建：27.1，候选布局。
        ["26620374"] = static () => new FM27_1_Layout(),
    };

    private readonly Dictionary<string, ILayout> _cache = new(StringComparer.Ordinal);

    /// <summary>按构建号解析布局。</summary>
    /// <param name="build">Steam 构建号；未知时为 <c>null</c>。</param>
    /// <param name="pluginVersion">插件版本，仅用于诊断与兜底。</param>
    /// <returns>布局；无法确定时为 <c>null</c>。</returns>
    public ILayout? Resolve(string? build, string? pluginVersion = null)
    {
        if (string.IsNullOrWhiteSpace(build))
        {
            return null;
        }

        if (_cache.TryGetValue(build, out var cached))
        {
            return cached;
        }

        if (KnownBuilds.TryGetValue(build, out var factory))
        {
            var known = factory();
            _cache[build] = known;
            return known;
        }

        // 运行期自动验证通过的构建：使用验证时登记的布局。
        if (Versioning.CompatibilityOverlay.TryResolveLayout(build, out var overlayLayout)
            && CreateByName(overlayLayout) is { } runtime)
        {
            _cache[build] = runtime;
            return runtime;
        }

        return null;
    }

    /// <summary>按布局名创建布局对象。</summary>
    /// <param name="name">布局名，例如 <c>FM27_1</c>。</param>
    /// <returns>布局；未知名称为 <c>null</c>。</returns>
    public static ILayout? CreateByName(string? name) => name switch
    {
        "FM27_0" => new FM27_0_Layout(),
        "FM27_1" => new FM27_1_Layout(),
        _ => null,
    };

    /// <summary>
    /// 按插件版本定位候选布局（仅用于自动验证，不用于放行）。
    /// 例如 <c>27.1.0+2505117</c> → <c>FM27_1</c>；主次版本未知时返回 <c>null</c>。
    /// </summary>
    /// <param name="pluginVersion">插件版本。</param>
    /// <returns>候选布局；无法判断时为 <c>null</c>。</returns>
    public static ILayout? ResolveByPluginVersion(string? pluginVersion)
    {
        if (string.IsNullOrWhiteSpace(pluginVersion))
        {
            return null;
        }

        var text = pluginVersion.Trim().Split('+', 2)[0];
        var parts = text.Split('.');
        if (parts.Length < 2
            || !int.TryParse(parts[0], out var major)
            || !int.TryParse(parts[1], out var minor)
            || major != 27)
        {
            return null;
        }

        return minor switch
        {
            0 => new FM27_0_Layout(),
            1 => new FM27_1_Layout(),
            _ => null,
        };
    }

    /// <summary>列出已知构建（诊断用）。</summary>
    /// <returns>构建号与该构建的布局名。</returns>
    public static IReadOnlyDictionary<string, string> KnownBuildMap() =>
        KnownBuilds.ToDictionary(item => item.Key, item => item.Value().Name, StringComparer.Ordinal);

    /// <summary>该构建是否已登记（不代表已通过验证）。</summary>
    /// <param name="build">构建号。</param>
    /// <returns>已登记时为 <c>true</c>。</returns>
    public static bool IsRegistered(string? build) =>
        !string.IsNullOrWhiteSpace(build) && KnownBuilds.ContainsKey(build);
}
