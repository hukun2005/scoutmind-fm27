using ScoutMind.FMReader.Engine;
using ScoutMind.FMReader.Layouts;
using ScoutMind.FMReader.Probes;
using ScoutMind.FMReader.Versioning;

namespace ScoutMind.Reader;

/// <summary>
/// 一次构建兼容性自动验证的结果，直接序列化为 <c>validate-build --json</c> 的输出。
/// </summary>
/// <param name="Build">被测构建号。</param>
/// <param name="AppId">Steam AppId。</param>
/// <param name="PluginVersion">插件版本。</param>
/// <param name="Layout">使用的候选布局。</param>
/// <param name="ReaderVersion">执行验证的读取器版本。</param>
/// <param name="ValidationRulesVersion">验证规则版本。</param>
/// <param name="GeneratedAt">生成时间。</param>
/// <param name="Verdict"><c>compatible</c> / <c>partially_compatible</c> / <c>incompatible</c> / <c>validation_failed</c>。</param>
/// <param name="Summary">面向用户的一句话结论。</param>
/// <param name="Capabilities">本次真实验证通过的能力。</param>
/// <param name="FailedChecks">未通过/证据不足的检查项。</param>
/// <param name="Checks">逐项检查结果。</param>
/// <param name="OverlayWritten">是否已写入运行期覆盖清单（只有 compatible 才写）。</param>
/// <param name="Diagnostics">读取器诊断。</param>
public sealed record BuildValidationReport(
    string Build,
    string? AppId,
    string? PluginVersion,
    string? Layout,
    string ReaderVersion,
    string ValidationRulesVersion,
    string GeneratedAt,
    string Verdict,
    string Summary,
    IReadOnlyList<string> Capabilities,
    IReadOnlyList<string> FailedChecks,
    IReadOnlyList<BuildValidationCheck> Checks,
    bool OverlayWritten,
    IReadOnlyList<string> Diagnostics);

/// <summary>一项验证检查。</summary>
/// <param name="Id">检查 ID。</param>
/// <param name="Status"><c>passed</c> / <c>failed</c> / <c>inconclusive</c> / <c>skipped</c>。</param>
/// <param name="Detail">证据摘要。</param>
public sealed record BuildValidationCheck(string Id, string Status, string Detail);

/// <summary>
/// 构建兼容性验证器：在未登记的构建上用候选布局重跑结构化探测，只有安全性检查全部通过才登记。
///
/// 它只读游戏内存，从不写入游戏；结论写入运行期覆盖清单，绝不直接改静态清单。
/// </summary>
public sealed class BuildValidator
{
    /// <summary>当前验证规则版本；规则变化后旧结论必须重验。</summary>
    public const string RulesVersion = "1";

    /// <summary>可参与验证的最小球员样本（存档必须真的载入）。</summary>
    public const int MinimumPlayerSamples = 20;

    private readonly GameBuildDetector _detector;
    private readonly LayoutResolver _layouts;
    private readonly CompatibilityRegistry _registry;

    /// <summary>创建验证器。</summary>
    public BuildValidator(
        GameBuildDetector? detector = null,
        LayoutResolver? layouts = null,
        CompatibilityRegistry? registry = null)
    {
        _detector = detector ?? new GameBuildDetector();
        _layouts = layouts ?? new LayoutResolver();
        _registry = registry ?? new CompatibilityRegistry();
    }

    /// <summary>执行验证。</summary>
    /// <param name="expectedBuild">前端/后端要求验证的构建号；为空时使用本机检测值。</param>
    /// <param name="cancellationToken">取消令牌。</param>
    /// <returns>验证报告。</returns>
    public async Task<BuildValidationReport> ValidateAsync(string? expectedBuild, CancellationToken cancellationToken)
    {
        var detected = _detector.Detect();
        var build = detected.Build;
        var diagnostics = new List<string>(detected.Diagnostics);

        if (string.IsNullOrWhiteSpace(build))
        {
            return Failed(
                expectedBuild ?? "unknown",
                detected.AppId,
                detected.PluginVersion,
                layout: null,
                "无法识别 FM27 构建号：请先启动游戏并加载存档。",
                new[] { "build_not_detected" },
                diagnostics);
        }

        if (!string.IsNullOrWhiteSpace(expectedBuild)
            && !string.Equals(expectedBuild.Trim(), build, StringComparison.Ordinal))
        {
            return Failed(
                build,
                detected.AppId,
                detected.PluginVersion,
                layout: null,
                $"当前游戏构建是 {build}，与请求验证的 {expectedBuild} 不一致；请先启动正确的游戏版本。",
                new[] { "build_mismatch" },
                diagnostics);
        }

        var layout = _layouts.Resolve(build, detected.PluginVersion)
            ?? LayoutResolver.ResolveByPluginVersion(detected.PluginVersion);
        if (layout is null)
        {
            return Failed(
                build,
                detected.AppId,
                detected.PluginVersion,
                layout: null,
                $"无法从插件版本 {detected.PluginVersion ?? "未知"} 确定候选布局；拒绝猜测。",
                new[] { "unsupported_layout" },
                diagnostics);
        }

        diagnostics.Add($"候选布局：{layout.Name}（来自插件版本 {detected.PluginVersion ?? "未知"}，未继承任何已验证结论）。");

        if (detected.ProcessId is null)
        {
            return Failed(
                build,
                detected.AppId,
                detected.PluginVersion,
                layout.Name,
                "FM27 未运行：请启动游戏并加载存档后再验证。",
                new[] { "game_not_running" },
                diagnostics);
        }

        DiagnosticReport report;
        try
        {
            var engine = new FMSuperScoutMemoryEngine();
            report = await engine.DiagnoseAsync(cancellationToken, layout).ConfigureAwait(false);
        }
        catch (OperationCanceledException)
        {
            throw;
        }
        catch (Exception ex)
        {
            diagnostics.Add($"诊断探测异常：{ex.Message}");
            return new BuildValidationReport(
                build,
                detected.AppId,
                detected.PluginVersion,
                layout.Name,
                ReaderInfo.Version,
                RulesVersion,
                DateTimeOffset.UtcNow.ToString("O"),
                "validation_failed",
                $"验证过程异常：{ex.Message}",
                Array.Empty<string>(),
                new[] { "diagnostic_exception" },
                Array.Empty<BuildValidationCheck>(),
                OverlayWritten: false,
                diagnostics);
        }

        diagnostics.AddRange(report.Diagnostics);

        var probes = report.Probes.ToDictionary(item => item.Name, StringComparer.Ordinal);
        ProbeOutcome? Probe(string name) => probes.TryGetValue(name, out var value) ? value : null;

        var checks = new List<BuildValidationCheck>();
        var failed = new List<string>();
        var capabilities = new List<string>();

        void Check(string id, bool passed, string detail, string? capability = null)
        {
            checks.Add(new BuildValidationCheck(id, passed ? "passed" : "failed", detail));
            if (passed)
            {
                if (capability is not null) capabilities.Add(capability);
            }
            else
            {
                failed.Add($"{id}: {detail}");
            }
        }

        var player = Probe("player");
        var playerSamples = player?.Samples ?? 0;
        Check(
            "players",
            player is { Status: ProbeStatus.Passed } && playerSamples >= MinimumPlayerSamples,
            player is null ? "没有球员探测结果" : $"球员探测 {player.Status}，样本 {playerSamples}（门槛 {MinimumPlayerSamples}）",
            "players");

        var execution = Probe("execution_layout");
        Check(
            "execution_layout",
            execution is { Status: ProbeStatus.Passed },
            execution is null ? "没有执行布局一致性结果" : execution.Note ?? execution.Status.ToString());

        var integrity = Probe("integrity");
        Check(
            "player_identity",
            integrity is { Status: ProbeStatus.Passed },
            integrity is null ? "没有身份完整性结果" : $"样本 {integrity.Samples}，检查 {integrity.PassedChecks} 通过 / {integrity.FailedChecks} 失败",
            "player_ids");

        var club = Probe("club");
        Check("clubs", club is { Status: ProbeStatus.Passed }, club is null ? "没有俱乐部探测结果" : club.Status.ToString(), "clubs");

        var contract = Probe("contract");
        Check(
            "contracts",
            contract is { Status: ProbeStatus.Passed },
            contract is null ? "没有合同探测结果" : contract.Status.ToString(),
            "contracts");

        var team = Probe("team");
        Check("teams", team is { Status: ProbeStatus.Passed }, team is null ? "没有球队探测结果" : team.Status.ToString(), "teams");

        var positions = Probe("position");
        Check("positions", positions is { Status: ProbeStatus.Passed }, positions is null ? "没有位置探测结果" : positions.Status.ToString(), "positions");

        var nationality = Probe("nation");
        Check("nationality", nationality is { Status: ProbeStatus.Passed }, nationality is null ? "没有国籍探测结果" : nationality.Status.ToString(), "nationality");

        // 转会记录没有 vtable，只能按形状识别；本次验证不宣称转会数据兼容。
        checks.Add(new BuildValidationCheck(
            "transfers",
            "inconclusive",
            "转会记录未在本次自动验证中逐条核对；同步前不会宣称转会数据兼容"));

        checks.Add(new BuildValidationCheck(
            "game_date",
            "inconclusive",
            "游戏日期来源未在本次自动验证中核对；保持未验证"));

        // 安全性 + 基础读取的必需集合。转会与游戏日期无法在本次自动验证中核对，
        // 但它们在既有已验证构建上同样未做自动核对，因此不作为同步阻塞项；
        // 报告里明确标记 inconclusive，能力清单也不会宣称它们兼容。
        var required = new[] { "players", "execution_layout", "player_identity", "clubs", "contracts", "teams", "positions", "nationality" };
        var requiredFailed = checks
            .Where(item => required.Contains(item.Id, StringComparer.Ordinal) && item.Status != "passed")
            .ToList();

        string verdict;
        string summary;
        if (player is { Status: ProbeStatus.Failed } || execution is { Status: ProbeStatus.Failed } || integrity is { Status: ProbeStatus.Failed })
        {
            verdict = "incompatible";
            summary = "核心结构探测失败：当前构建的内存布局与候选布局不一致，禁止同步。";
        }
        else if (playerSamples < MinimumPlayerSamples)
        {
            verdict = "validation_failed";
            summary = "球员样本不足：请进入存档并等待世界加载完成后再验证（至少 20 名可识别球员）。";
        }
        else if (requiredFailed.Count > 0)
        {
            verdict = "partially_compatible";
            summary = "基础读取通过，但部分基础能力未通过验证：只同步已验证的数据类型。";
        }
        else
        {
            verdict = "compatible";
            summary = "安全性检查与基础读取全部通过：当前构建可以安全同步基础数据。";
        }

        var overlayWritten = false;
        if (verdict == "compatible")
        {
            var fields = RevalidatedFields(layout);
            var entry = new OverlayEntry(
                Build: build,
                AppId: detected.AppId ?? string.Empty,
                Layout: layout.Name,
                PluginVersion: detected.PluginVersion ?? string.Empty,
                Status: "verified",
                VerifiedFields: fields,
                ReaderVersion: ReaderInfo.Version,
                ValidationRulesVersion: RulesVersion,
                VerifiedAt: DateTimeOffset.UtcNow.ToString("O"),
                Evidence: new[]
                {
                    $"validate-build {RulesVersion}：在构建 {build} 上用候选布局 {layout.Name} 重跑安全性检查与基础读取，全部通过",
                    $"球员样本 {playerSamples}，俱乐部/合同/球队/位置/国籍探测均通过；转会记录未验证",
                },
                Note: "本机自动验证通过；字段清单复用同布局的已验证基线，并已在新构建上重跑结构探测。");
            CompatibilityOverlay.WriteEntry(entry);
            overlayWritten = true;
            diagnostics.Add($"已写入运行期兼容覆盖清单：{CompatibilityOverlay.Path}");
        }

        return new BuildValidationReport(
            Build: build,
            AppId: detected.AppId,
            PluginVersion: detected.PluginVersion,
            Layout: layout.Name,
            ReaderVersion: ReaderInfo.Version,
            ValidationRulesVersion: RulesVersion,
            GeneratedAt: DateTimeOffset.UtcNow.ToString("O"),
            Verdict: verdict,
            Summary: summary,
            Capabilities: capabilities,
            FailedChecks: failed,
            Checks: checks,
            OverlayWritten: overlayWritten,
            Diagnostics: diagnostics);
    }

    /// <summary>取同布局已人工核对的字段清单，作为自动验证的字段基线。</summary>
    private IReadOnlyList<string> RevalidatedFields(ILayout layout)
    {
        var reference = _registry.Entries.Values
            .Where(item => item.Status == BuildStatus.Verified && string.Equals(item.Layout, layout.Name, StringComparison.Ordinal))
            .OrderByDescending(item => item.VerifiedFields.Count)
            .FirstOrDefault();
        return reference?.VerifiedFields is { Count: > 0 } fields ? fields : layout.RequiredFields;
    }

    private static BuildValidationReport Failed(
        string build,
        string? appId,
        string? pluginVersion,
        string? layout,
        string summary,
        IReadOnlyList<string> failedChecks,
        IReadOnlyList<string> diagnostics) =>
        new(
            Build: build,
            AppId: appId,
            PluginVersion: pluginVersion,
            Layout: layout,
            ReaderVersion: ReaderInfo.Version,
            ValidationRulesVersion: RulesVersion,
            GeneratedAt: DateTimeOffset.UtcNow.ToString("O"),
            Verdict: "validation_failed",
            Summary: summary,
            Capabilities: Array.Empty<string>(),
            FailedChecks: failedChecks,
            Checks: Array.Empty<BuildValidationCheck>(),
            OverlayWritten: false,
            Diagnostics: diagnostics);
}
