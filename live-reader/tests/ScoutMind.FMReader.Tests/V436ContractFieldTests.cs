using System.Text.Json;
using ScoutMind.FMReader.Integration;

namespace ScoutMind.FMReader.Tests;

/// <summary>
/// V4.3.6 Phase 3：合同按字段独立读取。一个字段失败不得把其他字段判为无效，
/// 没有证据的字段必须显式 UNAVAILABLE，绝不猜测。
/// </summary>
internal static class V436ContractFieldTests
{
    private static readonly GameIdentity Game = new("27.1", "26620374", "4530370");

    private static string Dump(string player)
        => $"{{\"meta\":{{\"generated\":\"2026-12-01T10:00:00\",\"myClub\":\"Everton\"}},\"players\":[{player}]}}";

    private static JsonElement Player(UpstreamDumpMapper mapper, string playerJson)
    {
        var mapped = mapper.Map(Dump(playerJson), Game, "1.0.0");
        using var document = JsonDocument.Parse(mapped.Payload);
        return document.RootElement.GetProperty("players")[0].Clone();
    }

    public static void Run(TestHarness harness)
    {
        var mapper = new UpstreamDumpMapper();

        harness.Run("合同：到期日与工资可读时分别标 VERIFIED", () =>
        {
            var player = Player(
                mapper,
                "{\"id\":12,\"name\":\"Bobby Thomas\",\"club\":\"Everton\",\"wage\":45000,\"expires\":\"2028-06-30\"}");
            var contract = player.GetProperty("contract");

            TestHarness.Equal("2028-06-30", contract.GetProperty("end_date").GetProperty("value").GetString(), "到期日");
            TestHarness.Equal("VERIFIED", contract.GetProperty("end_date").GetProperty("status").GetString(), "到期日状态");
            TestHarness.Equal(
                "game_memory_person_expires",
                contract.GetProperty("end_date").GetProperty("source").GetString(),
                "到期日来源");
            TestHarness.Equal(45000, contract.GetProperty("wage").GetProperty("value").GetInt32(), "工资");
            TestHarness.Equal("VERIFIED", contract.GetProperty("wage").GetProperty("status").GetString(), "工资状态");
            TestHarness.Equal("game_memory_person_wage", contract.GetProperty("wage").GetProperty("source").GetString(), "工资来源");

            // 旧字段仍保留，兼容既有消费者。
            TestHarness.Equal("2028-06-30", player.GetProperty("contract_end").GetString(), "顶层到期日");
            TestHarness.Equal(45000, player.GetProperty("wage").GetInt32(), "顶层工资");
        });

        harness.Run("合同：工资周期没有界面证据时为 UNAVAILABLE", () =>
        {
            var player = Player(mapper, "{\"id\":12,\"name\":\"Bobby Thomas\",\"club\":\"Everton\",\"wage\":45000}");
            var contract = player.GetProperty("contract");
            var period = contract.GetProperty("wage_period");

            TestHarness.Equal(JsonValueKind.Null, period.GetProperty("value").ValueKind, "周期不填值");
            TestHarness.Equal("UNAVAILABLE", period.GetProperty("status").GetString(), "周期状态");
            TestHarness.Equal("weekly_period_not_verified_against_ui", period.GetProperty("reason").GetString(), "周期原因");
        });

        harness.Run("合同：缺到期日不把工资一起判无效", () =>
        {
            var player = Player(mapper, "{\"id\":12,\"name\":\"Bobby Thomas\",\"club\":\"Everton\",\"wage\":1200}");
            var contract = player.GetProperty("contract");

            TestHarness.Equal("UNAVAILABLE", contract.GetProperty("end_date").GetProperty("status").GetString(), "到期日状态");
            TestHarness.Equal("VERIFIED", contract.GetProperty("wage").GetProperty("status").GetString(), "工资仍有效");
        });

        harness.Run("合同：到期日无法解析时标 UNVERIFIED 并给出原因", () =>
        {
            var player = Player(
                mapper,
                "{\"id\":12,\"name\":\"Bobby Thomas\",\"club\":\"Everton\",\"expires\":\"not-a-date\",\"wage\":1200}");
            var end = player.GetProperty("contract").GetProperty("end_date");

            TestHarness.Equal(JsonValueKind.Null, end.GetProperty("value").ValueKind, "不写猜测日期");
            TestHarness.Equal("UNVERIFIED", end.GetProperty("status").GetString(), "状态");
            TestHarness.Equal("contract_expiry_value_unparsable", end.GetProperty("reason").GetString(), "原因");
        });

        harness.Run("合同：工资为 0 时不能当作已验证工资", () =>
        {
            var player = Player(mapper, "{\"id\":12,\"name\":\"Bobby Thomas\",\"club\":\"Everton\",\"wage\":0}");
            var wage = player.GetProperty("contract").GetProperty("wage");

            TestHarness.Equal(JsonValueKind.Null, wage.GetProperty("value").ValueKind, "0 不写成工资");
            TestHarness.Equal("UNVERIFIED", wage.GetProperty("status").GetString(), "状态");
            TestHarness.Equal("non_positive_wage_needs_ui_confirmation", wage.GetProperty("reason").GetString(), "原因");
        });

        harness.Run("合同：没有合同证据的字段全部显式 UNAVAILABLE", () =>
        {
            var player = Player(mapper, "{\"id\":12,\"name\":\"Bobby Thomas\",\"club\":\"Everton\"}");
            var contract = player.GetProperty("contract");
            foreach (var field in new[]
                     {
                         "start_date", "contract_type", "renewal_status", "release_clause", "bonuses", "state",
                     })
            {
                var node = contract.GetProperty(field);
                TestHarness.Equal("UNAVAILABLE", node.GetProperty("status").GetString(), $"{field} 状态");
                TestHarness.Equal(JsonValueKind.Null, node.GetProperty("value").ValueKind, $"{field} 不填值");
                TestHarness.True(node.GetProperty("reason").GetString() is { Length: > 0 }, $"{field} 必须有原因");
            }
        });
    }
}
