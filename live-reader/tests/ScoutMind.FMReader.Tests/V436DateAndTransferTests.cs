using System.Text.Json;
using ScoutMind.FMReader.Discovery;
using ScoutMind.FMReader.Integration;

namespace ScoutMind.FMReader.Tests;

/// <summary>V4.3.6：游戏日期不得用赛程日期冒充；Deal Table 读取失败不得折算成 0 条。</summary>
internal static class V436DateAndTransferTests
{
    private static readonly GameIdentity Game = new("27.1", "26620374", "4530370");

    private static string Dump(string metaExtra, string player = "{\"id\":12,\"name\":\"A\",\"club\":\"Everton\"}")
        => $"{{\"meta\":{{\"generated\":\"2026-12-01T10:00:00\",\"myClub\":\"Everton\",{metaExtra}}},\"players\":[{player}]}}";

    public static void Run(TestHarness harness)
    {
        var mapper = new UpstreamDumpMapper();

        harness.Run("日期：赛程比赛日期不写入 game_date，只作为未验证候选", () =>
        {
            var mapped = mapper.Map(
                Dump("\"gameDate\":\"2027-08-21\",\"gameDateSource\":\"memory\""),
                Game,
                "1.0.0");
            using var document = JsonDocument.Parse(mapped.Payload);
            var scan = document.RootElement.GetProperty("scan");

            TestHarness.Equal(JsonValueKind.Null, scan.GetProperty("game_date").ValueKind, "赛程日期必须是 null");
            TestHarness.Equal(
                "unverified_schedule_reference",
                scan.GetProperty("game_date_status").GetString(),
                "必须标记为未验证的赛程参考");
            var candidate = scan.GetProperty("game_date_candidates")[0];
            TestHarness.Equal("2027-08-21", candidate.GetProperty("date").GetString(), "候选保留原日期");
            TestHarness.Equal("unverified", candidate.GetProperty("verification").GetString(), "候选不得被标为已验证");
        });

        harness.Run("日期：系统日期回退同样不写入 game_date", () =>
        {
            var mapped = mapper.Map(
                Dump("\"gameDate\":\"2027-12-01\",\"gameDateSource\":\"derived\""),
                Game,
                "1.0.0");
            using var document = JsonDocument.Parse(mapped.Payload);
            var scan = document.RootElement.GetProperty("scan");

            TestHarness.Equal(JsonValueKind.Null, scan.GetProperty("game_date").ValueKind, "回退日期不得冒充游戏日期");
            TestHarness.Equal(
                "unverified_derived_system_date",
                scan.GetProperty("game_date_status").GetString(),
                "回退来源必须显式标注");
        });

        harness.Run("转会：上游未报告读表结果时状态为 NOT_STARTED，而不是 0 条", () =>
        {
            var mapped = mapper.Map(Dump("\"gameDate\":\"2027-08-24\",\"gameDateSource\":\"memory\""), Game, "1.0.0");
            using var document = JsonDocument.Parse(mapped.Payload);
            TestHarness.Equal(
                "NOT_STARTED",
                document.RootElement.GetProperty("transfers_read_status").GetString(),
                "缺失读表结果不能当作真实空记录");
        });

        harness.Run("转会：布局不支持与真实空记录必须区分", () =>
        {
            var unsupported = mapper.Map(
                Dump("\"gameDate\":\"2027-08-24\",\"gameDateSource\":\"memory\",\"dealRecords\":0,\"dealTableStatus\":\"LAYOUT_UNSUPPORTED\""),
                Game,
                "1.0.0");
            using var document = JsonDocument.Parse(unsupported.Payload);
            TestHarness.Equal(
                "LAYOUT_UNSUPPORTED",
                document.RootElement.GetProperty("transfers_read_status").GetString(),
                "形态匹配 0 条必须报告布局不支持");

            var found = mapper.Map(
                Dump("\"gameDate\":\"2027-08-24\",\"gameDateSource\":\"memory\",\"dealRecords\":3,\"dealAgreed\":1,\"dealTableStatus\":\"DATA_FOUND\""),
                Game,
                "1.0.0");
            using var foundDocument = JsonDocument.Parse(found.Payload);
            TestHarness.Equal(
                "DATA_FOUND",
                foundDocument.RootElement.GetProperty("transfers_read_status").GetString(),
                "有原始记录时必须报告 DATA_FOUND");
            TestHarness.Equal(
                3,
                foundDocument.RootElement.GetProperty("transfer_diagnostics").GetProperty("raw_deal_records").GetInt32(),
                "原始记录数必须原样保留");
        });

        harness.Run("转会：身份匹配失败与部分数据必须与布局不支持区分", () =>
        {
            var identityFailed = mapper.Map(
                Dump("\"gameDate\":\"2027-08-24\",\"gameDateSource\":\"memory\",\"dealRecords\":0,\"dealShapeHits\":4,\"dealTableStatus\":\"IDENTITY_UNRESOLVED\""),
                Game,
                "1.0.0");
            using var identityDocument = JsonDocument.Parse(identityFailed.Payload);
            TestHarness.Equal(
                "IDENTITY_UNRESOLVED",
                identityDocument.RootElement.GetProperty("transfers_read_status").GetString(),
                "形态命中但身份失败必须报告 IDENTITY_UNRESOLVED");
            TestHarness.Equal(
                4,
                identityDocument.RootElement.GetProperty("transfer_diagnostics").GetProperty("identity_unresolved").GetInt32(),
                "身份未匹配数必须保留");

            var partial = mapper.Map(
                Dump("\"gameDate\":\"2027-08-24\",\"gameDateSource\":\"memory\",\"dealRecords\":3,\"dealShapeHits\":5,\"dealAgreed\":1,\"dealTableStatus\":\"PARTIAL_DATA\""),
                Game,
                "1.0.0");
            using var partialDocument = JsonDocument.Parse(partial.Payload);
            TestHarness.Equal(
                "PARTIAL_DATA",
                partialDocument.RootElement.GetProperty("transfers_read_status").GetString(),
                "部分记录身份未匹配必须报告 PARTIAL_DATA");

            var readFailed = mapper.Map(
                Dump("\"gameDate\":\"2027-08-24\",\"gameDateSource\":\"memory\",\"dealRecords\":0,\"dealTableStatus\":\"READ_FAILED\""),
                Game,
                "1.0.0");
            using var failedDocument = JsonDocument.Parse(readFailed.Payload);
            TestHarness.Equal(
                "READ_FAILED",
                failedDocument.RootElement.GetProperty("transfers_read_status").GetString(),
                "扫描异常必须报告 READ_FAILED");
        });

        harness.Run("存档：滚动备份文件不属于候选存档", () =>
        {
            TestHarness.True(
                SaveFileLocator.IsRollingBackup(@"C:\saves\last save overwrite backup.fm"),
                "backup 文件必须被排除");
            TestHarness.True(!SaveFileLocator.IsRollingBackup(@"C:\saves\hu kun-埃弗顿.fm"), "正常存档不得被排除");
        });
    }
}
