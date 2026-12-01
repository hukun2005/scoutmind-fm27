using System.Text.Json;
using ScoutMind.FMReader.Integration;

namespace ScoutMind.FMReader.Tests;

/// <summary>V4.3.6 Phase 2：姓名来源与验证状态必须如实标注，缺失时不得伪造姓名。</summary>
internal static class V436PlayerNameTests
{
    private static readonly GameIdentity Game = new("27.1", "26620374", "4530370");

    private static string Dump(string player)
        => $"{{\"meta\":{{\"generated\":\"2026-12-01T10:00:00\",\"myClub\":\"Everton\"}},\"players\":[{player}]}}";

    public static void Run(TestHarness harness)
    {
        var mapper = new UpstreamDumpMapper();

        harness.Run("姓名：英文原名来自游戏内存，标记为 VERIFIED_GAME_NAME", () =>
        {
            var mapped = mapper.Map(
                Dump("{\"id\":12,\"name\":\"Bobby Thomas\",\"club\":\"Everton\"}"),
                Game,
                "1.0.0");
            using var document = JsonDocument.Parse(mapped.Payload);
            var player = document.RootElement.GetProperty("players")[0];

            TestHarness.Equal("VERIFIED_GAME_NAME", player.GetProperty("name_status").GetString(), "状态");
            TestHarness.Equal("game_memory_name", player.GetProperty("name_source").GetString(), "来源");
            TestHarness.Equal(true, player.GetProperty("name_verified").GetBoolean(), "已验证");
            TestHarness.Equal(JsonValueKind.Null, player.GetProperty("name_language").ValueKind, "非中文名不声明语言");
        });

        harness.Run("姓名：游戏内中文名标记为 VERIFIED_CHINESE_NAME", () =>
        {
            var mapped = mapper.Map(
                Dump("{\"id\":12,\"name\":\"波比·托马斯\",\"club\":\"Everton\"}"),
                Game,
                "1.0.0");
            using var document = JsonDocument.Parse(mapped.Payload);
            var player = document.RootElement.GetProperty("players")[0];

            TestHarness.Equal("VERIFIED_CHINESE_NAME", player.GetProperty("name_status").GetString(), "状态");
            TestHarness.Equal("zh-CN", player.GetProperty("name_language").GetString(), "语言");
        });

        harness.Run("姓名：上游 null 姓名不得被当成真名", () =>
        {
            var mapped = mapper.Map(
                Dump("{\"id\":12,\"name\":null,\"club\":\"Everton\"}"),
                Game,
                "1.0.0");
            using var document = JsonDocument.Parse(mapped.Payload);

            TestHarness.Equal(0, document.RootElement.GetProperty("players").GetArrayLength(), "不得导入无姓名行");
            TestHarness.Equal(false, document.RootElement.GetProperty("coverage").GetProperty("player_names").GetBoolean(), "覆盖率为否");
            TestHarness.True(
                mapped.Warnings.Any(item => item.Contains("NAME_UNAVAILABLE", StringComparison.Ordinal)),
                "必须说明姓名不可用");
        });

        harness.Run("姓名：历史占位符 ? 不得被当成真名", () =>
        {
            var mapped = mapper.Map(
                Dump("{\"id\":12,\"name\":\"?\",\"club\":\"Everton\"}"),
                Game,
                "1.0.0");
            using var document = JsonDocument.Parse(mapped.Payload);

            TestHarness.Equal(0, document.RootElement.GetProperty("players").GetArrayLength(), "占位符不得成为姓名");
            TestHarness.Equal("NAME_UNAVAILABLE", UpstreamDumpMapper.NameStatus("?"), "状态判定");
        });
    }
}
