using ScoutMind.FMReader.Layouts;
using ScoutMind.FMReader.Versioning;

namespace ScoutMind.FMReader.Tests;

/// <summary>运行期兼容覆盖清单：自动验证结论必须同时影响闸门、注册表与布局解析。</summary>
internal static class CompatibilityOverlayTests
{
    public static void Run(TestHarness harness)
    {
        var path = Path.Combine(Path.GetTempPath(), $"scoutmind-overlay-{Guid.NewGuid():N}.json");
        var previous = Environment.GetEnvironmentVariable(CompatibilityOverlay.EnvironmentVariable);
        Environment.SetEnvironmentVariable(CompatibilityOverlay.EnvironmentVariable, path);

        try
        {
            harness.Run("覆盖清单：写入新构建后闸门放行、布局可解析、注册表允许扫描", () =>
            {
                CompatibilityOverlay.WriteEntry(new OverlayEntry(
                    Build: "26797085",
                    AppId: "4530370",
                    Layout: "FM27_1",
                    PluginVersion: "27.1.0+2505117",
                    Status: "verified",
                    VerifiedFields: new[]
                    {
                        "PERO_FIRST_NAME", "PERO_SECOND_NAME", "PERO_COMMON_NAME", "PERO_DOB",
                        "PLAO_POSITIONS", "PERO_NATION", "CON_EXPIRY", "CON_SQUAD_NUMBER",
                        "CON_TEAM", "TEAM_CLUB", "CLUB_NAME",
                    },
                    ReaderVersion: "0.1.0",
                    ValidationRulesVersion: "1",
                    VerifiedAt: DateTimeOffset.UtcNow.ToString("O"),
                    Evidence: new[] { "测试：结构探测通过" },
                    Note: "测试条目"));

                var resolved = new LayoutResolver().Resolve("26797085");
                TestHarness.Equal<string?>("FM27_1", resolved?.Name, "覆盖清单应给出布局");

                var gate = new VersionGate(VersionGate.LoadEmbedded());
                var result = gate.Evaluate("4530370", "26797085", "27.1.0+2505117");
                TestHarness.True(result.AllowScan, "覆盖清单里的 verified 构建应放行");

                var registry = new CompatibilityRegistry(CompatibilityRegistry.LoadEmbedded());
                TestHarness.True(registry.AllowsScan("26797085"), "注册表应允许扫描");

                // 只标记闸门字段，布局的 BlockingStatus 必须变成 Verified，才真的能扫描。
                var layout = new FM27_1_Layout();
                registry.Apply("26797085", layout);
                TestHarness.Equal(FieldStatus.Verified, layout.BlockingStatus, "闸门字段应全部 Verified");
            });

            harness.Run("覆盖清单：candidate 不会被闸门放行", () =>
            {
                CompatibilityOverlay.WriteEntry(new OverlayEntry(
                    Build: "27777777",
                    AppId: "4530370",
                    Layout: "FM27_1",
                    PluginVersion: "27.1.0+1",
                    Status: "candidate",
                    VerifiedFields: Array.Empty<string>(),
                    ReaderVersion: "0.1.0",
                    ValidationRulesVersion: "1",
                    VerifiedAt: null,
                    Evidence: Array.Empty<string>(),
                    Note: "部分验证"));
                var gate = new VersionGate(VersionGate.LoadEmbedded());
                TestHarness.True(!gate.Evaluate("4530370", "27777777", "27.1.0+1").AllowScan,
                    "candidate 覆盖条目不得放行");
            });

            harness.Run("插件版本兜底：27.1 解析到 FM27_1，未知主版本不猜", () =>
            {
                TestHarness.Equal<string?>("FM27_1", LayoutResolver.ResolveByPluginVersion("27.1.0+2505117")?.Name,
                    "27.1 应给出 FM27_1");
                TestHarness.True(LayoutResolver.ResolveByPluginVersion("28.0.0") is null, "未知主版本必须返回 null");
                TestHarness.True(LayoutResolver.ResolveByPluginVersion(null) is null, "空版本必须返回 null");
            });
        }
        finally
        {
            Environment.SetEnvironmentVariable(CompatibilityOverlay.EnvironmentVariable, previous);
            try
            {
                File.Delete(path);
            }
            catch (IOException)
            {
            }
        }
    }
}
