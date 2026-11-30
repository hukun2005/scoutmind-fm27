using System.Text.Json;
using ScoutMind.Contracts;

namespace ScoutMind.Reader.Tests;

/// <summary>ScanWriter 文件安全：原子写入、重试上限、失败不破坏上一份有效文件。</summary>
public static class ScanWriterTests
{
    /// <summary>注册并执行 ScanWriter 用例。</summary>
    /// <param name="harness">测试框架。</param>
    public static async Task RunAsync(TestHarness harness)
    {
        var baseRoot = Path.Combine(AppContext.BaseDirectory, "test-tmp", "scan-writer");

        await harness.CaseAsync("ScanWriter 写入信封与边车，不留 .tmp", async () =>
        {
            var root = FreshDirectory(Path.Combine(baseRoot, "happy"));
            var written = await new ScanWriter(root).WriteAsync(Envelope("scan-happy"), Meta("scan-happy"), CancellationToken.None);

            Assert.FileExists(written.EnvelopePath, "信封必须落盘");
            Assert.FileExists(written.MetaPath, "边车必须落盘");
            Assert.False(File.Exists(written.EnvelopePath + ".tmp"), "不得遗留信封临时文件");
            Assert.False(File.Exists(written.MetaPath + ".tmp"), "不得遗留边车临时文件");

            using var document = JsonDocument.Parse(await File.ReadAllTextAsync(written.EnvelopePath));
            Assert.Equal(
                "scan-happy",
                document.RootElement.GetProperty("scan").GetProperty("scanId").GetString(),
                "信封中的 scanId 应正确");
        });

        await harness.CaseAsync("同一 scan_id 重写会替换内容且保持有效 JSON", async () =>
        {
            var root = FreshDirectory(Path.Combine(baseRoot, "overwrite"));
            var writer = new ScanWriter(root);
            var first = await writer.WriteAsync(Envelope("scan-same", "0.1.0"), Meta("scan-same"), CancellationToken.None);
            var second = await writer.WriteAsync(Envelope("scan-same", "0.2.0"), Meta("scan-same"), CancellationToken.None);

            Assert.Equal(first.EnvelopePath, second.EnvelopePath, "同一 scan_id 输出同一路径");
            using var document = JsonDocument.Parse(await File.ReadAllTextAsync(second.EnvelopePath));
            Assert.Equal(
                "0.2.0",
                document.RootElement.GetProperty("readerVersion").GetString(),
                "重写后必须是新内容");
            Assert.False(File.Exists(second.EnvelopePath + ".tmp"), "重写后不得遗留临时文件");
        });

        harness.Case("ReplaceWithRetry 目标被占用时有限重试后失败，旧文件不被破坏", () =>
        {
            var root = FreshDirectory(Path.Combine(baseRoot, "locked"));
            var target = Path.Combine(root, "scan-locked.json");
            File.WriteAllText(target, "old-content");
            var source = target + ".tmp";
            File.WriteAllText(source, "new-content");

            var handle = new FileStream(target, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            try
            {
                var error = Assert.Throws<IOException>(
                    () => ScanWriter.ReplaceWithRetry(source, target, attempts: 2, delayCapMs: 1),
                    "目标被占用时应在有限重试后抛出 IOException");
                Assert.Contains(error.Message, "无法替换扫描文件", "错误信息必须指出目标文件");
                Assert.True(File.Exists(source), "失败时临时文件保留，便于排查");
            }
            finally
            {
                handle.Dispose();
            }

            Assert.Equal("old-content", File.ReadAllText(target), "旧的有效文件内容必须保持不变");
        });

        await harness.CaseAsync("写入阶段的异常不会破坏上一份有效文件", async () =>
        {
            var root = FreshDirectory(Path.Combine(baseRoot, "write-fail"));
            var writer = new ScanWriter(root);
            var first = await writer.WriteAsync(Envelope("scan-keep", "0.1.0"), Meta("scan-keep"), CancellationToken.None);
            var before = await File.ReadAllTextAsync(first.EnvelopePath);

            // 用目录占住 .tmp 路径，让写入阶段直接失败（不进入替换阶段）。
            Directory.CreateDirectory(first.EnvelopePath + ".tmp");
            try
            {
                await writer.WriteAsync(Envelope("scan-keep", "9.9.9"), Meta("scan-keep"), CancellationToken.None);
                throw new AssertionException("写入失败场景应抛出异常");
            }
            catch (AssertionException)
            {
                throw;
            }
            catch (Exception)
            {
                // 预期失败：具体异常类型随平台不同，关键是旧文件不受影响。
            }

            Assert.Equal(before, await File.ReadAllTextAsync(first.EnvelopePath), "上一份有效文件必须保持不变");
        });
    }

    private static string FreshDirectory(string path)
    {
        if (Directory.Exists(path))
        {
            Directory.Delete(path, recursive: true);
        }

        Directory.CreateDirectory(path);
        return path;
    }

    private static ScanEnvelope Envelope(string scanId, string readerVersion = "0.1.0")
    {
        using var playerDocument = JsonDocument.Parse("{\"record_id\":\"p-1\",\"name\":\"Test Player\"}");
        return new ScanEnvelope(
            SchemaVersion: "1.0",
            Source: "fm27_live_reader",
            ReaderVersion: readerVersion,
            Game: new ScanGame("27.1.0", "26620374", "4530370"),
            Scan: new ScanMetadata(scanId, "2026-11-18T03:00:00Z", "2027-03-01", "1001"),
            Coverage: new Dictionary<string, bool> { ["players"] = true },
            Warnings: new List<string>(),
            Clubs: new List<JsonElement>(),
            Players: new List<JsonElement> { playerDocument.RootElement.Clone() },
            Transfers: new List<JsonElement>(),
            Manager: null);
    }

    private static ScanMeta Meta(string scanId) => new(
        SchemaVersion: 1,
        ScanId: scanId,
        AttemptId: scanId,
        ExitCode: 0,
        DurationMs: 10,
        StartedAt: DateTimeOffset.UtcNow,
        FinishedAt: DateTimeOffset.UtcNow,
        OutputFile: null,
        StdoutFile: null,
        StderrFile: null,
        PlayersCount: 1,
        TransfersCount: 0,
        Warnings: new List<string>(),
        Diagnostics: new List<string>(),
        ReaderVersion: "0.1.0");
}
