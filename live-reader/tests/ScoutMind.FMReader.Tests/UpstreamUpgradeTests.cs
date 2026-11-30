using FMSuperScout;
using ScoutMind.FMReader.Layouts;

namespace ScoutMind.FMReader.Tests;

/// <summary>上游 1.7.4 选择性升级的回归测试：版本声明与 dump 替换重试。</summary>
internal static class UpstreamUpgradeTests
{
    public static void Run(TestHarness harness)
    {
        harness.Run("Fields.FM27 同时验证 27.0 与 27.1", () =>
        {
            TestHarness.True(Fields.FM27.IsVerified(0), "27.0 应被登记为已验证");
            TestHarness.True(Fields.FM27.IsVerified(1), "27.1 应被登记为已验证");
            TestHarness.True(!Fields.FM27.IsVerified(2), "27.2 未验证，必须返回 false");
            TestHarness.True(!Fields.FM27.IsVerified(-1), "负数 minor 必须返回 false");
        });

        harness.Run("Fields.SupportedVersion 取已验证的最新 minor", () =>
        {
            TestHarness.Equal("27.1", Fields.FM27.SupportedVersion, "FM27 的最新已验证版本应为 27.1");
            TestHarness.Equal("26.3", Fields.FM26.SupportedVersion, "FM26 仍应为 26.3");
            TestHarness.True(!Fields.FM26.IsVerified(0), "FM26 不应把 26.0 当成已验证");
        });

        harness.Run("ScoutMind 布局的 minor 必须被上游声明覆盖", () =>
        {
            ILayout[] layouts = { new FM27_0_Layout(), new FM27_1_Layout() };
            foreach (var layout in layouts)
            {
                TestHarness.Equal(27, layout.Major, $"{layout.Name} 的主版本应为 27");
                TestHarness.True(
                    Fields.FM27.IsVerified(layout.Minor),
                    $"{layout.Name} 的 minor={layout.Minor} 不在上游 VerifiedMinors 中");
            }
        });

        harness.Run("未知主版本不得回落到已登记布局", () =>
        {
            TestHarness.True(ReferenceEquals(Fields.FM27, Fields.ForVersion(27)), "27 应解析到 FM27");
            TestHarness.True(Fields.ForVersion(28) is null, "28 未登记时必须返回 null");
            TestHarness.True(ReferenceEquals(Fields.FM27, Fields.All[0]), "All[0] 应为最新布局 FM27");
        });

        harness.Run("ReplaceWithRetry 在目标被释放后完成替换", () =>
        {
            var root = TempDirectory();
            try
            {
                var src = Path.Combine(root, "dump.json.tmp");
                var dst = Path.Combine(root, "dump.json");
                File.WriteAllText(src, "new");
                File.WriteAllText(dst, "old");

                using var held = new FileStream(dst, FileMode.Open, FileAccess.Read, FileShare.None);
                var release = Task.Run(async () =>
                {
                    await Task.Delay(120).ConfigureAwait(false);
                    held.Dispose();
                });

                Dumper.ReplaceWithRetry(src, dst, attempts: 40, delayCapMs: 20);
                release.GetAwaiter().GetResult();

                TestHarness.Equal("new", File.ReadAllText(dst), "目标文件应被新内容替换");
                TestHarness.True(!File.Exists(src), "临时文件应已移动");
            }
            finally
            {
                TryDeleteDirectory(root);
            }
        });

        harness.Run("ReplaceWithRetry 最终失败时保留旧文件与临时文件", () =>
        {
            var root = TempDirectory();
            try
            {
                var src = Path.Combine(root, "dump.json.tmp");
                var dst = Path.Combine(root, "dump.json");
                File.WriteAllText(src, "new");
                File.WriteAllText(dst, "old");

                var held = new FileStream(dst, FileMode.Open, FileAccess.Read, FileShare.None);
                try
                {
                    TestHarness.Throws<IOException>(
                        () => Dumper.ReplaceWithRetry(src, dst, attempts: 2, delayCapMs: 1),
                        "目标持续被占用时应抛出 IOException");
                }
                finally
                {
                    held.Dispose();
                }

                TestHarness.Equal("old", File.ReadAllText(dst), "失败时不得破坏旧的有效文件");
                TestHarness.True(File.Exists(src), "失败时应保留临时文件以便重试");
            }
            finally
            {
                TryDeleteDirectory(root);
            }
        });
    }

    private static string TempDirectory()
    {
        var path = Path.Combine(Path.GetTempPath(), "v434-upstream-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(path);
        return path;
    }

    private static void TryDeleteDirectory(string path)
    {
        try
        {
            Directory.Delete(path, recursive: true);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }
}
