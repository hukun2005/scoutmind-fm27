using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace ScoutMind.FMReader.Integration;

/// <summary>映射过程中发现的缺口，原样进入 <c>warnings</c>，不静默丢弃。</summary>
public sealed class MappingDiagnostics
{
    /// <summary>上游出现但 ScoutMind 没有对应字段的属性名（去重）。</summary>
    public SortedSet<string> UnmappedAttributes { get; } = new(StringComparer.Ordinal);

    /// <summary>上游出现但未建模的球员字段名（去重）。</summary>
    public SortedSet<string> IgnoredFields { get; } = new(StringComparer.Ordinal);

    /// <summary>无法解析的合同日期个数。</summary>
    public int InvalidContractDates { get; set; }

    /// <summary>成功读到合同到期日的球员数。</summary>
    public int ContractEndRead { get; set; }

    /// <summary>成功读到工资的球员数。</summary>
    public int WageRead { get; set; }

    /// <summary>无法解析出生日期的球员数。</summary>
    public int InvalidBirthDates { get; set; }

    /// <summary>没有俱乐部的球员数。</summary>
    public int PlayersWithoutClub { get; set; }

    /// <summary>带整数 <c>teamType</c> 的球员数。</summary>
    public int PlayersWithTeamType { get; set; }

    /// <summary>已按 teamType 代码映射为一线队/预备队/青年队的球员数。</summary>
    public int PlayersWithTeamTier { get; set; }

    /// <summary>没有可用身份（哨兵 / 缺失 / 非法 ID）的球员数。</summary>
    public int UnresolvedPlayers { get; set; }

    /// <summary>上游 ID 为 <c>0xFFFFFFFF</c> 的球员数。</summary>
    public int SentinelUidPlayers { get; set; }

    /// <summary>上游完全没有 id 的球员数。</summary>
    public int MissingUidPlayers { get; set; }

    /// <summary>上游姓名缺失或只是占位符（例如 <c>?</c>）的球员数。</summary>
    public int MissingNames { get; set; }

    /// <summary>id 存在但不是合法身份的球员数。</summary>
    public int InvalidUidPlayers { get; set; }

    /// <summary>上游提供“已达成未执行”转会的球员数（写入 agreed_transfer，不进入历史已完成统计）。</summary>
    public int AgreedTransfers { get; set; }

    /// <summary>额外告警。</summary>
    public List<string> Notes { get; } = new();
}

/// <summary>映射结果。</summary>
/// <param name="Payload">符合 ScoutMind 扫描协议的 JSON 文本。</param>
/// <param name="Players">球员数。</param>
/// <param name="Clubs">俱乐部数。</param>
/// <param name="Coverage">覆盖域。</param>
/// <param name="Warnings">告警。</param>
/// <param name="PlayersWithValidUid">拥有合法 UID 的球员数。</param>
/// <param name="PlayersUnresolved">只作为无身份观察输出的球员数。</param>
public sealed record MappedPayload(
    string Payload,
    int Players,
    int Clubs,
    IReadOnlyDictionary<string, bool> Coverage,
    IReadOnlyList<string> Warnings,
    int PlayersWithValidUid = 0,
    int PlayersUnresolved = 0);

/// <summary>
/// 把上游 FMSuperScout 的 dump（<c>meta</c> / <c>players</c> / <c>staff</c>）转换成 ScoutMind 标准扫描协议。
///
/// 三条硬规则：
/// <list type="number">
/// <item>不知道就留空：字段缺失写 <c>null</c> 或不写，绝不填 0 或猜一个值；</item>
/// <item>上游没有的数据域写进 <c>coverage=false</c> 并附告警（转会、租借、所有权、梯队）；</item>
/// <item>球员与俱乐部的关联用稳定 uid：俱乐部 uid 由名称规范化得到（与后端 ClubResolver 同一算法），
/// 因此重复扫描不会产生重复俱乐部。</item>
/// </list>
/// </summary>
public sealed partial class UpstreamDumpMapper
{
    private readonly IReadOnlyDictionary<string, string> _attributeMap;
    private readonly IReadOnlySet<string> _unmappedAttributes;
    private readonly IReadOnlySet<string> _ignoredFields;

    /// <summary>使用嵌入的属性映射表。</summary>
    public UpstreamDumpMapper()
        : this(LoadEmbeddedAttributes())
    {
    }

    /// <summary>使用给定映射（测试可注入）。</summary>
    /// <param name="attributes">上游属性名 → 协议键。</param>
    /// <param name="unmapped">已知不映射的属性名。</param>
    /// <param name="ignored">已知不建模的球员字段。</param>
    public UpstreamDumpMapper(
        IReadOnlyDictionary<string, string> attributes,
        IReadOnlySet<string>? unmapped = null,
        IReadOnlySet<string>? ignored = null)
    {
        _attributeMap = attributes ?? throw new ArgumentNullException(nameof(attributes));
        _unmappedAttributes = unmapped ?? new HashSet<string>(StringComparer.Ordinal);
        _ignoredFields = ignored ?? new HashSet<string>(StringComparer.Ordinal);
    }

    /// <summary>把上游 dump 文本映射为协议报文。</summary>
    /// <param name="dumpJson">上游 dump 的 JSON 文本。</param>
    /// <param name="game">游戏版本/构建/AppId（读取器检测结果，优先于 dump 里的值）。</param>
    /// <param name="readerVersion">读取器版本。</param>
    /// <param name="scanId">扫描 ID；为空时按 dump 内容哈希生成。</param>
    /// <returns>映射结果。</returns>
    public MappedPayload Map(string dumpJson, GameIdentity game, string readerVersion, string? scanId = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(dumpJson);
        using var document = JsonDocument.Parse(dumpJson, new JsonDocumentOptions { MaxDepth = 128 });
        var root = document.RootElement;
        var meta = root.TryGetProperty("meta", out var metaElement) && metaElement.ValueKind == JsonValueKind.Object
            ? metaElement
            : default;
        var players = root.TryGetProperty("players", out var playersElement) && playersElement.ValueKind == JsonValueKind.Array
            ? playersElement
            : default;

        var diagnostics = new MappingDiagnostics();
        var warnings = new List<string>();
        var clubs = new Dictionary<string, JsonObject>(StringComparer.Ordinal);
        var playerNodes = new JsonArray();
        var validUidPlayers = 0;
        var unresolvedPlayers = 0;

        var myClubName = ReadString(meta, "myClub");
        var myClubUid = ReadInt(meta, "myClubUid");
        string? userClubUid = null;
        if (!string.IsNullOrWhiteSpace(myClubName))
        {
            userClubUid = ClubUid(myClubName);
            var userClub = NewClub(userClubUid, myClubName, isUserClub: true, reputation: ReadInt(meta, "myClubRep"));
            if (myClubUid is { } clubUid) userClub["external_uid"] = clubUid;
            clubs[userClubUid] = userClub;
        }
        else
        {
            warnings.Add("上游没有提供主执教俱乐部（meta.myClub 为空）：需要在 ScoutMind 里手动指定本队。");
        }

        var managerName = ReadString(meta, "manager")?.Trim();
        var managerUid = ReadInt(meta, "managerUid");
        JsonObject? manager = null;
        if (!string.IsNullOrWhiteSpace(managerName))
        {
            if (LooksLikeManagerPlaceholder(managerName))
            {
                warnings.Add($"上游只提供经理 ID（{managerName}），没有姓名：经理身份保持未知。");
            }
            else
            {
                manager = new JsonObject
                {
                    ["name"] = managerName,
                    ["source"] = "upstream_meta",
                    ["confidence"] = "low",
                };
                if (managerUid is { } uid) manager["uid"] = uid;
            }
        }
        else
        {
            warnings.Add("上游没有提供经理名（meta.manager 为空）：经理身份保持未知。");
        }

        var gameDate = ReadString(meta, "gameDate");
        var gameDateSource = ReadString(meta, "gameDateSource");
        var generated = ReadString(meta, "generated");
        var dealRecords = ReadInt(meta, "dealRecords");
        var dealShapeHits = ReadInt(meta, "dealShapeHits");
        var dealAgreed = ReadInt(meta, "dealAgreed");
        var dealTableStatus = ReadString(meta, "dealTableStatus");
        var rowIndex = 0;
        foreach (var player in players.EnumerateArray())
        {
            rowIndex++;
            if (player.ValueKind != JsonValueKind.Object)
            {
                continue;
            }

            var node = MapPlayer(player, rowIndex, generated, clubs, diagnostics, userClubUid);
            if (node is null)
            {
                continue;
            }

            playerNodes.Add(node);
            if (node.ContainsKey("save_local_uid"))
            {
                validUidPlayers++;
            }
            else
            {
                unresolvedPlayers++;
            }
        }

        var coverage = BuildCoverage(playerNodes.Count, clubs.Count, diagnostics);
        // 分母用实际输出的球员数：姓名缺失被跳过的行不应算进合同可读比例。
        warnings.AddRange(BuildWarnings(meta, diagnostics, coverage, playerNodes.Count));
        warnings.AddRange(BuildDateAndTransferWarnings(gameDate, gameDateSource, dealRecords, dealShapeHits, dealTableStatus));

        var payload = new JsonObject
        {
            ["schema_version"] = "1.1",
            ["source"] = "fm27_live_reader",
            ["reader_version"] = readerVersion,
            ["game"] = new JsonObject
            {
                ["version"] = game.Version,
                ["build"] = game.Build,
                ["app_id"] = game.AppId,
            },
            ["scan"] = new JsonObject
            {
                ["scan_id"] = scanId ?? StableScanId(game, generated, players.GetArrayLength()),
                ["observed_at"] = NormalizeTimestamp(generated),
                // 上游 gameDate 来自球队赛程（最近/下一场比赛日期）或系统日期回退，不是世界时钟。
                // 依据任务书禁止把这类日期当游戏日期，这里只保留为未验证候选。
                ["game_date"] = null,
                ["game_date_status"] = GameDateStatus(gameDate, gameDateSource),
                ["game_date_candidates"] = BuildGameDateCandidates(gameDate, gameDateSource),
                ["user_club_uid"] = userClubUid,
                ["user_club_external_uid"] = myClubUid,
            },
            ["transfers_read_status"] = TransferReadStatus(dealRecords, dealShapeHits, dealTableStatus),
            ["transfer_diagnostics"] = new JsonObject
            {
                ["raw_deal_records"] = dealRecords,
                // 形态命中数：在身份/球队过滤之前统计，用来区分“结构不支持”与“身份匹配失败”。
                ["shape_hits"] = dealShapeHits,
                ["identity_matched"] = dealRecords,
                ["identity_unresolved"] = dealShapeHits is { } shape && dealRecords is { } matched
                    ? Math.Max(0, shape - matched)
                    : (int?)null,
                ["agreed_deals"] = dealAgreed,
                ["table_status"] = dealTableStatus,
            },
            ["coverage"] = ToJsonObject(coverage),
            ["warnings"] = new JsonArray(warnings.Select(static item => (JsonNode)JsonValue.Create(item)!).ToArray()),
            ["clubs"] = new JsonArray(clubs.Values.Select(static club => (JsonNode)club.DeepClone()).ToArray()),
            ["players"] = playerNodes,
            ["transfers"] = new JsonArray(),
        };

        if (manager is not null)
        {
            payload["manager"] = manager;
        }

        return new MappedPayload(
            payload.ToJsonString(new JsonSerializerOptions { WriteIndented = false }),
            playerNodes.Count,
            clubs.Count,
            coverage,
            warnings,
            validUidPlayers,
            unresolvedPlayers);
    }

    /// <summary>
    /// 游戏日期状态。上游 <c>gameDateSource=memory</c> 实际读的是球队赛程的比赛日期，
    /// <c>derived</c> 是系统日期回退，两者都不是世界时钟，因此绝不写成可信游戏日期。
    /// </summary>
    public static string GameDateStatus(string? gameDate, string? source)
    {
        if (string.IsNullOrWhiteSpace(gameDate))
        {
            return "absent";
        }

        return source?.Trim().ToLowerInvariant() switch
        {
            "memory" => "unverified_schedule_reference",
            "derived" => "unverified_derived_system_date",
            _ => "unverified_unknown_source",
        };
    }

    private static JsonArray BuildGameDateCandidates(string? gameDate, string? source)
    {
        var array = new JsonArray();
        var normalized = NormalizeDate(gameDate);
        if (normalized is null)
        {
            return array;
        }

        var sourceKey = source?.Trim().ToLowerInvariant() switch
        {
            "memory" => "team_schedule_match_date",
            "derived" => "derived_system_date",
            _ => "unknown_upstream_source",
        };
        var note = sourceKey switch
        {
            "team_schedule_match_date" => "上游从球队赛程对象读取的比赛日期，不是游戏世界时钟；仅作赛程参考。",
            "derived_system_date" => "上游用系统月日拼出的回退日期，不是游戏世界时钟。",
            _ => "上游未说明日期来源，不能当作游戏世界日期。",
        };
        array.Add(new JsonObject
        {
            ["date"] = normalized,
            ["source"] = sourceKey,
            ["verification"] = "unverified",
            ["note"] = note,
        });
        return array;
    }

    /// <summary>
    /// 姓名状态：来自游戏人物对象的姓名只要非空即视为已验证；含中日韩文字时标记为中文名。
    /// 缺失时返回 <c>NAME_UNAVAILABLE</c>，绝不生成替代姓名。
    /// </summary>
    public static string NameStatus(string? name)
    {
        if (string.IsNullOrWhiteSpace(name) || IsNamePlaceholder(name))
        {
            return "NAME_UNAVAILABLE";
        }

        return ContainsCjk(name) ? "VERIFIED_CHINESE_NAME" : "VERIFIED_GAME_NAME";
    }

    /// <summary>上游历史版本会用 <c>?</c> 等占位符表示“读不到姓名”，不能当成真名。</summary>
    private static bool IsNamePlaceholder(string? name)
    {
        if (string.IsNullOrWhiteSpace(name))
        {
            return true;
        }

        var trimmed = name.Trim();
        return trimmed is "?" or "-" or "—" or "unknown" or "Unknown" or "UNKNOWN";
    }

    /// <summary>是否含有中日韩统一表意文字。</summary>
    private static bool ContainsCjk(string value)
    {
        foreach (var ch in value)
        {
            if (ch is >= '\u3400' and <= '\u9fff')
            {
                return true;
            }
        }

        return false;
    }

    private static string TransferReadStatus(int? dealRecords, int? shapeHits, string? tableStatus)
    {
        var status = tableStatus?.Trim().ToUpperInvariant();
        if (dealRecords is null)
        {
            // 没有记录计数时，只有上游明确给出的状态可用；其余一律 NOT_STARTED。
            return status switch
            {
                "READ_FAILED" => "READ_FAILED",
                "BLOCKED" => "BLOCKED",
                "LAYOUT_UNSUPPORTED" => "LAYOUT_UNSUPPORTED",
                "SUPPORTED_EMPTY" => "SUPPORTED_EMPTY",
                _ => "NOT_STARTED",
            };
        }

        if (dealRecords > 0)
        {
            return status switch
            {
                // Reader 已经确认部分记录身份无法匹配，必须原样上报，不能降级成完整数据。
                "PARTIAL_DATA" => "PARTIAL_DATA",
                "IDENTITY_UNRESOLVED" => "IDENTITY_UNRESOLVED",
                _ => "DATA_FOUND",
            };
        }

        // 形态命中 > 0 但身份匹配为 0：这是身份匹配失败，不是结构不支持。
        if (shapeHits is > 0 || status is "IDENTITY_UNRESOLVED")
        {
            return "IDENTITY_UNRESOLVED";
        }

        return status switch
        {
            "SUPPORTED_EMPTY" => "SUPPORTED_EMPTY",
            "LAYOUT_UNSUPPORTED" => "LAYOUT_UNSUPPORTED",
            "READ_FAILED" => "READ_FAILED",
            "BLOCKED" => "BLOCKED",
            "PARTIAL_DATA" => "PARTIAL_DATA",
            _ => "UNKNOWN",
        };
    }

    private static IEnumerable<string> BuildDateAndTransferWarnings(
        string? gameDate,
        string? source,
        int? dealRecords,
        int? shapeHits,
        string? tableStatus)
    {
        var warnings = new List<string>();
        if (!string.IsNullOrWhiteSpace(gameDate))
        {
            warnings.Add(
                $"上游 gameDate={NormalizeDate(gameDate) ?? gameDate}（来源 {source ?? "未知"}）不是经过验证的世界时钟："
                + "已作为未验证候选保留，没有写入游戏日期。");
        }

        if (dealRecords is null)
        {
            warnings.Add("上游没有报告 Deal Table 读取结果：转会状态为 NOT_STARTED，不能当作 0 条。");
        }
        else if (dealRecords == 0)
        {
            var status = tableStatus?.Trim().ToUpperInvariant();
            string message;
            if (status == "SUPPORTED_EMPTY")
            {
                message = "Deal Table 结构受支持但本次确实没有记录（SUPPORTED_EMPTY）。";
            }
            else if (status == "READ_FAILED")
            {
                message = "Deal Table 扫描失败（READ_FAILED）：这是读取失败，不是转会数为 0。";
            }
            else if (status == "BLOCKED")
            {
                message = "Deal Table 读取被安全门拒绝（BLOCKED）：没有产生任何转会结论。";
            }
            else if (status == "IDENTITY_UNRESOLVED")
            {
                message = shapeHits is { } identityShape
                    ? $"Deal Table 形态匹配到 {identityShape} 条记录，但身份/球队无法匹配（IDENTITY_UNRESOLVED）："
                      + "这是身份映射问题，不是转会数为 0。"
                    : "Deal Table 读取到记录形态，但身份无法匹配（IDENTITY_UNRESOLVED）：这是身份映射问题，不是转会数为 0。";
            }
            else if (shapeHits is > 0)
            {
                message =
                    $"Deal Table 未匹配到可确认记录（LAYOUT_UNSUPPORTED）：另有 {shapeHits} 条哨兵/日期形态候选"
                    + "未通过身份/球队校验，不作为 Deal 记录，也不推断为转会。";
            }
            else
            {
                message = "Deal Table 未匹配到任何记录（LAYOUT_UNSUPPORTED/UNKNOWN）：这是读取能力问题，不是转会数为 0。";
            }
            warnings.Add(message);
        }
        else if (shapeHits is { } shape && shape > dealRecords)
        {
            warnings.Add(
                $"Deal Table 形态匹配 {shape} 条，其中 {dealRecords} 条身份匹配成功（PARTIAL_DATA）："
                + "未匹配的记录保持未知，不做推断。");
        }

        return warnings;
    }

    private JsonObject? MapPlayer(
        JsonElement player,
        int rowIndex,
        string? dumpGenerated,
        Dictionary<string, JsonObject> clubs,
        MappingDiagnostics diagnostics,
        string? userClubUid)
    {
        var name = ReadString(player, "name");
        if (string.IsNullOrWhiteSpace(name) || IsNamePlaceholder(name))
        {
            // 逐行记录会产生数万条告警；只在汇总告警里报告数量。
            diagnostics.MissingNames++;
            return null;
        }

        var identity = ReadIdentity(player);
        var rawExpires = ReadString(player, "expires");
        var contractEnd = NormalizeDate(rawExpires);
        if (contractEnd is not null)
        {
            diagnostics.ContractEndRead++;
        }
        else if (rawExpires is not null)
        {
            diagnostics.InvalidContractDates++;
        }

        var rawWage = ReadInt(player, "wage");
        var wage = rawWage is > 0 ? rawWage : null;
        if (wage is not null)
        {
            diagnostics.WageRead++;
        }

        var node = new JsonObject
        {
            ["name"] = name,
            // 姓名来自游戏自身的人物对象（probe 已验证该字段可读），不是翻译或推断。
            ["name_status"] = NameStatus(name),
            ["name_source"] = "game_memory_name",
            ["name_verified"] = true,
            ["name_language"] = ContainsCjk(name) ? "zh-CN" : null,
            ["birth_date"] = BirthDate(player, diagnostics),
            ["nationality"] = Nationality(player),
            ["position"] = ReadString(player, "pos"),
            ["ca"] = PositiveOrNull(player, "ca"),
            ["pa"] = PositiveOrNull(player, "pa"),
            ["market_value"] = PositiveOrNull(player, "value"),
            ["wage"] = wage,
            ["contract_end"] = contractEnd,
            // V4.3.6 Phase 3：合同按字段拆分，每个字段独立记录状态与来源。
            // 只有游戏人物对象里真实读到的到期日和工资可标 VERIFIED；其余字段没有已验证布局，保持 UNAVAILABLE。
            ["contract"] = BuildContract(contractEnd, rawExpires is not null, wage, rawWage is not null),
            ["height_cm"] = PositiveOrNull(player, "height"),
            ["foot"] = MapFoot(ReadString(player, "foot")),
            ["world_reputation"] = ReadInt(player, "worldRep"),
        };

        if (identity.IsValid)
        {
            // 只有合法 UID 才写 save_local_uid；identity 块是新协议的显式声明，老后端仍可读旧字段。
            node["save_local_uid"] = identity.Raw;
            node["identity"] = new JsonObject
            {
                ["kind"] = "save_local_uid",
                ["value"] = identity.Raw,
            };
        }
        else
        {
            CountUnresolved(identity.Status, diagnostics);
            var evidence = new JsonObject
            {
                ["source"] = "fmsuperscout_dump",
                ["field"] = "id",
                ["row_index"] = rowIndex,
            };
            if (dumpGenerated is not null)
            {
                evidence["dump_generated"] = dumpGenerated;
            }

            var unresolved = new JsonObject
            {
                ["kind"] = "unresolved",
                ["reason"] = identity.Reason,
                ["uid_status"] = identity.StatusText,
                ["source_record_id"] = $"dump_row:{rowIndex}",
                ["evidence"] = evidence,
            };
            if (identity.Raw is not null)
            {
                unresolved["raw_uid"] = identity.Raw;
            }

            node["identity"] = unresolved;
        }

        var clubName = ReadString(player, "club");
        if (string.IsNullOrWhiteSpace(clubName))
        {
            diagnostics.PlayersWithoutClub++;
        }
        else
        {
            var clubUid = ClubUid(clubName);
            if (!clubs.TryGetValue(clubUid, out var club))
            {
                club = NewClub(clubUid, clubName, isUserClub: string.Equals(clubUid, userClubUid, StringComparison.Ordinal),
                    reputation: ReadInt(player, "clubRep"));
                clubs[clubUid] = club;
            }
            else if (ReadInt(player, "clubRep") is { } reputation
                     && (ReadNodeInt(club, "reputation") is null || ReadNodeInt(club, "reputation") < reputation))
            {
                club["reputation"] = reputation;
            }

            node["club_uid"] = clubUid;
        }

        if (ReadInt(player, "teamType") is { } teamTypeCode)
        {
            // 上游只在有俱乐部的行给出整数 teamType。FM27 实测（Everton：0=一线队 23 人、
            // 10/12=青年队 44 人）与上游字段说明一致：0=一线队，1-9=预备/其他，>=10=青年队。
            // 原始代码一并输出，后端可以按代码复核，不把未知值硬塞进任何一档。
            diagnostics.PlayersWithTeamType++;
            node["team_type_code"] = teamTypeCode;
            var tier = teamTypeCode switch
            {
                0 => "senior",
                >= 1 and <= 9 => "reserve",
                >= 10 and <= 20 => "youth",
                _ => "unknown",
            };
            if (tier != "unknown")
            {
                node["team_type"] = tier;
                diagnostics.PlayersWithTeamTier++;
            }
        }

        // 上游只导出“已达成但尚未执行”的转会协议（transferTo/transferDate）。
        // 它是真实数据，但不是历史已完成转会，因此只写 agreed_transfer（后端导入为 pending），
        // 绝不进入 transfers 历史数组，也不计入转会支出统计。
        var agreedTo = ReadString(player, "transferTo");
        if (!string.IsNullOrWhiteSpace(agreedTo))
        {
            var agreedUid = ClubUid(agreedTo);
            if (!clubs.ContainsKey(agreedUid))
            {
                clubs[agreedUid] = NewClub(agreedUid, agreedTo, isUserClub: false, reputation: null);
            }

            var agreed = new JsonObject { ["to_club_uid"] = agreedUid };
            var agreedDate = NormalizeDate(ReadString(player, "transferDate"));
            if (agreedDate is not null)
            {
                agreed["transfer_date"] = agreedDate;
            }

            node["agreed_transfer"] = agreed;
            diagnostics.AgreedTransfers++;
        }

        var attributes = MapAttributes(player, diagnostics);
        if (attributes.Count > 0)
        {
            node["attributes"] = attributes;
        }

        var availability = BuildAvailability(player, attributes);
        if (availability.Count > 0)
        {
            node["availability"] = availability;
        }

        foreach (var property in player.EnumerateObject())
        {
            if (!KnownPlayerFields.Contains(property.Name))
            {
                diagnostics.IgnoredFields.Add(property.Name);
            }
        }

        return node;
    }

    private JsonObject MapAttributes(JsonElement player, MappingDiagnostics diagnostics)
    {
        var result = new JsonObject();
        if (!player.TryGetProperty("attrs", out var attrs) || attrs.ValueKind != JsonValueKind.Object)
        {
            return result;
        }

        foreach (var attribute in attrs.EnumerateObject())
        {
            if (_attributeMap.TryGetValue(attribute.Name, out var key))
            {
                if (attribute.Value.ValueKind == JsonValueKind.Number && attribute.Value.TryGetInt32(out var value))
                {
                    result[key] = value;
                }

                continue;
            }

            if (_unmappedAttributes.Contains(attribute.Name))
            {
                continue;
            }

            diagnostics.UnmappedAttributes.Add(attribute.Name);
        }

        return result;
    }

    private static JsonObject BuildAvailability(JsonElement player, JsonObject attributes)
    {
        var availability = new JsonObject();
        var hasFlag = false;
        foreach (var (field, key) in AvailabilityFields)
        {
            if (player.TryGetProperty(field, out var value) && value.ValueKind is JsonValueKind.True or JsonValueKind.False)
            {
                availability[key] = value.GetBoolean();
                hasFlag = true;
            }
        }

        if (attributes.TryGetPropertyValue("injury_proneness", out var proneness))
        {
            availability["injury_proneness"] = proneness?.DeepClone();
        }

        return hasFlag || availability.Count > 0 ? availability : new JsonObject();
    }

    private static readonly (string Field, string Key)[] AvailabilityFields =
    {
        ("listed", "listed"),
        ("loanListed", "loan_listed"),
        ("notForSale", "not_for_sale"),
        ("setForRelease", "set_for_release"),
    };

    private static readonly HashSet<string> KnownPlayerFields = new(StringComparer.Ordinal)
    {
        "id", "name", "age", "dob", "birthYear", "birthDoy", "nat", "natId", "club", "div", "ca", "pa",
        "wage", "expires", "pos", "posArr", "posNat", "foot", "height", "value", "askingPrice", "wageDemand",
        "listed", "loanListed", "notForSale", "setForRelease", "clubRep", "worldRep", "teamType", "attrs",
        "transferTo", "transferDate",
        "ambition", "loyalty", "professionalism", "adaptability", "pressure", "sportsmanship", "temperament",
        "controversy", "job", "jobId", "jobPrefs", "prefJob", "state", "v", "source",
    };

    private static JsonObject NewClub(string uid, string name, bool isUserClub, int? reputation)
    {
        var club = new JsonObject
        {
            ["uid"] = uid,
            ["name"] = name,
            ["is_user_club"] = isUserClub,
        };
        if (reputation is not null)
        {
            club["reputation"] = reputation.Value;
        }

        return club;
    }

    private Dictionary<string, bool> BuildCoverage(int players, int clubs, MappingDiagnostics diagnostics)
    {
        return new Dictionary<string, bool>(StringComparer.Ordinal)
        {
            ["players"] = players > 0,
            ["player_names"] = players > 0 && diagnostics.MissingNames < players,
            ["clubs"] = clubs > 0,
            ["identity"] = players > 0,
            ["unresolved_identity"] = players > 0,
            // 合同是分字段能力：只有真正读到到期日才认为合同域有数据，工资单独统计。
            ["contracts"] = diagnostics.ContractEndRead > 0,
            ["contract_wages"] = diagnostics.WageRead > 0,
            ["teams"] = diagnostics.PlayersWithTeamTier > 0,
            ["team_tiers"] = diagnostics.PlayersWithTeamTier > 0,
            ["loans"] = false,
            ["ownership"] = false,
            ["agreed_transfers"] = diagnostics.AgreedTransfers > 0,
            ["transfers"] = false,
            ["statistics"] = false,
        };
    }

    private List<string> BuildWarnings(
        JsonElement meta,
        MappingDiagnostics diagnostics,
        IReadOnlyDictionary<string, bool> coverage,
        int players)
    {
        var warnings = new List<string>(diagnostics.Notes);
        if (coverage["transfers"] is false)
        {
            warnings.Add("上游 dump 不含转会历史与逐场统计：转会与表现模块只能显示已有数据。");
        }

        if (diagnostics.AgreedTransfers > 0)
        {
            warnings.Add(
                $"{diagnostics.AgreedTransfers} 名球员存在已达成但未执行的转会：按 pending 交易导入，"
                + "不计入历史支出，也不视为已完成。");
        }

        if (coverage["loans"] is false)
        {
            warnings.Add("上游 dump 不含 parentClub / loanClub / ownerTeamType：租借与所有权标为未知，不做推断。");
        }

        if (coverage["teams"] is false)
        {
            warnings.Add("上游 dump 没有可用的球队层级代码：梯队归属需要导入阵容 CSV。");
        }

        if (diagnostics.PlayersWithTeamType > 0)
        {
            warnings.Add(
                $"{diagnostics.PlayersWithTeamTier}/{diagnostics.PlayersWithTeamType} 名球员按 teamType 代码映射了梯队"
                + "（0=一线队，1-9=预备/其他，>=10=青年队）；原始代码保存在 team_type_code，未知值不归类。");
        }

        if (diagnostics.PlayersWithoutClub > 0)
        {
            warnings.Add($"{diagnostics.PlayersWithoutClub} 名球员没有俱乐部名称：保持为未知，不归入任何俱乐部。");
        }

        if (diagnostics.MissingNames > 0)
        {
            warnings.Add(
                $"{diagnostics.MissingNames} 名球员的姓名缺失或只是占位符：标记为 NAME_UNAVAILABLE 并跳过，"
                + "没有生成替代姓名。");
        }

        if (diagnostics.SentinelUidPlayers > 0)
        {
            warnings.Add(
                $"{diagnostics.SentinelUidPlayers} 名球员的上游 ID 是哨兵 0xFFFFFFFF（4294967295）："
                + "已按无身份观察（identity.kind=unresolved）输出，不写 save_local_uid，也不会合并成一个球员。");
        }

        if (diagnostics.MissingUidPlayers > 0)
        {
            warnings.Add($"{diagnostics.MissingUidPlayers} 名球员上游没有提供 ID：保留为无身份观察，不丢弃。");
        }

        if (diagnostics.InvalidUidPlayers > 0)
        {
            warnings.Add($"{diagnostics.InvalidUidPlayers} 名球员的 ID 不是合法身份（0 或非数字）：保留原始值并进入待确认。");
        }

        if (diagnostics.UnmappedAttributes.Count > 0)
        {
            warnings.Add($"以下属性 ScoutMind 没有对应字段，已忽略：{string.Join("、", diagnostics.UnmappedAttributes)}。");
        }

        if (diagnostics.InvalidContractDates > 0)
        {
            warnings.Add($"{diagnostics.InvalidContractDates} 条合同到期日无法解析，留空未填。");
        }

        if (players > 0)
        {
            warnings.Add(
                $"合同分字段读取：到期日可读 {diagnostics.ContractEndRead}/{players}，工资可读 {diagnostics.WageRead}/{players}；"
                + "开始日期、合同类型、续约状态、解约条款、奖金与合同状态没有已验证字段，已逐字段标记 UNAVAILABLE。");
        }

        if (diagnostics.InvalidBirthDates > 0)
        {
            warnings.Add($"{diagnostics.InvalidBirthDates} 名球员出生日期无法解析，留空未填。");
        }

        if (ReadString(meta, "versionOk") is null
            && meta.ValueKind == JsonValueKind.Object
            && meta.TryGetProperty("versionOk", out var versionOk)
            && versionOk.ValueKind == JsonValueKind.False)
        {
            warnings.Add("上游自检 versionOk=false：它按更早的版本假设解析当前游戏，字段可靠性需要复核。");
        }

        if (players == 0)
        {
            warnings.Add("本次扫描没有读到任何球员。");
        }

        return warnings;
    }

    /// <summary>
    /// 合同字段记录。每个字段独立给出 <c>value / status / source / reason</c>；
    /// 一个字段读不到不会把其他字段一起判为无效。
    /// </summary>
    /// <param name="value">字段值；<c>null</c> 表示不可用。</param>
    /// <param name="status">VERIFIED / PARTIALLY_VERIFIED / UNAVAILABLE / UNVERIFIED / CONFLICT。</param>
    /// <param name="source">取值来源。</param>
    /// <param name="reason">不可用或未验证时的具体原因。</param>
    private static JsonObject ContractField(object? value, string status, string source, string? reason)
    {
        // JsonValue.Create(object) 会生成无法序列化的自定义节点，这里按实际类型显式转换。
        JsonNode? valueNode = value switch
        {
            null => null,
            int number => JsonValue.Create(number),
            long number => JsonValue.Create(number),
            string text => JsonValue.Create(text),
            _ => JsonValue.Create(value.ToString()),
        };

        return new JsonObject
        {
            ["value"] = valueNode,
            ["status"] = status,
            ["source"] = source,
            ["reason"] = reason,
        };
    }

    private static JsonObject UnavailableContractField(string reason)
        => ContractField(null, "UNAVAILABLE", "not_provided_by_reader", reason);

    /// <summary>
    /// 构建分字段合同对象。
    ///
    /// 已由真实内存/界面探索确认可读的只有两个字段：
    /// <list type="bullet">
    /// <item>到期日：人物对象完整合同 <c>CON_EXPIRY</c>（probe 通过）；</item>
    /// <item>周薪：完整合同 <c>CON_WEEKLY_WAGE</c>（probe 通过），但周期单位只有上游注释，未在界面核对。</item>
    /// </list>
    /// 其余字段（开始日期、类型、续约、解约条款、奖金、合同状态）没有已验证的布局或 OCR 证据，
    /// 一律标 <c>UNAVAILABLE</c>，绝不猜测数值。
    /// </summary>
    private static JsonObject BuildContract(string? endDate, bool expiresObserved, int? wage, bool wageObserved)
    {
        var endStatus = endDate is not null
            ? "VERIFIED"
            : expiresObserved ? "UNVERIFIED" : "UNAVAILABLE";
        var endReason = endDate is not null
            ? null
            : expiresObserved ? "contract_expiry_value_unparsable" : "upstream_dump_missing_contract_expiry";

        var wageStatus = wage is not null
            ? "VERIFIED"
            : wageObserved ? "UNVERIFIED" : "UNAVAILABLE";
        var wageReason = wage is not null
            ? null
            : wageObserved ? "non_positive_wage_needs_ui_confirmation" : "upstream_dump_missing_wage";

        return new JsonObject
        {
            ["end_date"] = ContractField(endDate, endStatus, "game_memory_person_expires", endReason),
            ["wage"] = ContractField(wage, wageStatus, "game_memory_person_wage", wageReason),
            // 上游读取的是“周薪”原始值，但周期单位尚未在游戏界面核对，不能声称已知。
            ["wage_period"] = UnavailableContractField("weekly_period_not_verified_against_ui"),
            ["start_date"] = UnavailableContractField("no_verified_contract_start_layout"),
            ["contract_type"] = UnavailableContractField("no_verified_contract_type_field"),
            ["renewal_status"] = UnavailableContractField("no_verified_renewal_status_field"),
            ["release_clause"] = UnavailableContractField("no_verified_release_clause_field"),
            ["bonuses"] = UnavailableContractField("upstream_dump_has_no_bonus_fields"),
            // CON_STATUS_FLAGS 是转会挂牌状态位，不是合同有效性；不能拿来推断合同状态。
            ["state"] = UnavailableContractField("status_flags_are_transfer_listing_not_contract_state"),
        };
    }

    private string? BirthDate(JsonElement player, MappingDiagnostics diagnostics)
    {
        var year = ReadInt(player, "birthYear");
        var doy = ReadInt(player, "birthDoy");
        if (year is null || doy is null || year < 1900 || doy < 1 || doy > 366)
        {
            // 没有 birthYear/birthDoy 时尝试 dob（部分导出是年份字符串），仍不可靠则留空。
            var dob = ReadString(player, "dob");
            if (dob is not null && DateOnly.TryParseExact(dob, "yyyy-MM-dd", CultureInfo.InvariantCulture,
                    DateTimeStyles.None, out var exact))
            {
                return exact.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            }

            diagnostics.InvalidBirthDates++;
            return null;
        }

        try
        {
            var date = new DateTime(year.Value, 1, 1, 0, 0, 0, DateTimeKind.Unspecified)
                .AddDays(doy.Value - 1);
            if (date.Year != year.Value)
            {
                diagnostics.InvalidBirthDates++;
                return null;
            }

            return date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        }
        catch (ArgumentOutOfRangeException)
        {
            diagnostics.InvalidBirthDates++;
            return null;
        }
    }


    private static string? Nationality(JsonElement player)
    {
        if (!player.TryGetProperty("nat", out var nat))
        {
            return null;
        }

        if (nat.ValueKind == JsonValueKind.Array)
        {
            foreach (var item in nat.EnumerateArray())
            {
                if (item.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(item.GetString()))
                {
                    return item.GetString();
                }
            }

            return null;
        }

        return nat.ValueKind == JsonValueKind.String ? nat.GetString() : null;
    }

    private static int? PositiveOrNull(JsonElement element, string name)
    {
        var value = ReadInt(element, name);
        return value is > 0 ? value : null;
    }

    private static int? ReadInt(JsonElement element, string name)
    {
        if (element.ValueKind != JsonValueKind.Object || !element.TryGetProperty(name, out var value))
        {
            return null;
        }

        return value.ValueKind switch
        {
            JsonValueKind.Number when value.TryGetInt32(out var number) => number,
            JsonValueKind.String when int.TryParse(value.GetString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed) => parsed,
            _ => null,
        };
    }

    private static int? ReadNodeInt(JsonObject node, string name)
    {
        if (node[name] is not JsonValue value)
        {
            return null;
        }

        return value.TryGetValue<int>(out var number) ? number : null;
    }

    /// <summary>读取上游 <c>id</c> 并判定身份；缺失、哨兵与非法值都不会被当成合法 UID。</summary>
    private static IdentityAssessment ReadIdentity(JsonElement player)
    {
        if (player.ValueKind != JsonValueKind.Object || !player.TryGetProperty("id", out var value))
        {
            return PlayerIdentityClassifier.Classify(null);
        }

        return value.ValueKind switch
        {
            JsonValueKind.Number when value.TryGetInt64(out var number) => PlayerIdentityClassifier.Classify(number),
            JsonValueKind.String => PlayerIdentityClassifier.ClassifyText(value.GetString()),
            JsonValueKind.Null => PlayerIdentityClassifier.Classify(null),
            _ => new IdentityAssessment(IdentityStatus.InvalidUid, null, "invalid_uid_type"),
        };
    }

    private static void CountUnresolved(IdentityStatus status, MappingDiagnostics diagnostics)
    {
        diagnostics.UnresolvedPlayers++;
        switch (status)
        {
            case IdentityStatus.SentinelUid:
                diagnostics.SentinelUidPlayers++;
                break;
            case IdentityStatus.MissingUid:
                diagnostics.MissingUidPlayers++;
                break;
            default:
                diagnostics.InvalidUidPlayers++;
                break;
        }
    }

    private static long? ReadLong(JsonElement element, string name)
    {
        if (element.ValueKind != JsonValueKind.Object || !element.TryGetProperty(name, out var value))
        {
            return null;
        }

        return value.ValueKind switch
        {
            JsonValueKind.Number when value.TryGetInt64(out var number) => number,
            JsonValueKind.String when long.TryParse(value.GetString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed) => parsed,
            _ => null,
        };
    }

    private static bool LooksLikeManagerPlaceholder(string value)
    {
        var trimmed = value.Trim();
        if (trimmed.Length < 2 || trimmed.All(char.IsDigit))
        {
            return true;
        }

        return trimmed.Length > 2
            && trimmed[0] == '('
            && trimmed[^1] == ')'
            && trimmed[1..^1].All(char.IsDigit);
    }

    private static string? ReadString(JsonElement element, string name)
    {
        if (element.ValueKind != JsonValueKind.Object || !element.TryGetProperty(name, out var value))
        {
            return null;
        }

        if (value.ValueKind != JsonValueKind.String)
        {
            return null;
        }

        var text = value.GetString();
        return string.IsNullOrWhiteSpace(text) ? null : text.Trim();
    }

    /// <summary>上游惯用脚标签（多语言）→ 协议枚举；未知留空。</summary>
    /// <param name="value">上游标签。</param>
    /// <returns><c>right</c> / <c>left</c> / <c>both</c>；未知为 <c>null</c>。</returns>
    public static string? MapFoot(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        var text = value.Trim().ToLowerInvariant();
        return text switch
        {
            "rechts" or "right" or "droit" or "derecho" or "destro" or "prawo" or "rechter" => "right",
            "links" or "left" or "gauche" or "izquierdo" or "sinistro" or "lewo" or "linker" => "left",
            "beide" or "beid" or "both" or "either" or "les deux" or "ambos" or "entrambi" or "obojetnie" or "obojętnie" => "both",
            _ => null,
        };
    }

    /// <summary>把上游日期/时间字符串规范化为 ISO 日期；无法解析时为 <c>null</c>。</summary>
    /// <param name="value">上游字符串。</param>
    /// <returns><c>yyyy-MM-dd</c> 或 <c>null</c>。</returns>
    public static string? NormalizeDate(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        var text = value.Trim();
        if (DateOnly.TryParseExact(text, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var exact))
        {
            return exact.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        }

        if (DateTime.TryParse(text, CultureInfo.InvariantCulture, DateTimeStyles.None, out var parsed))
        {
            return parsed.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        }

        return null;
    }

    /// <summary>把上游时间戳规范化为 ISO-8601（UTC 语义未知，因此不加 Z）。</summary>
    /// <param name="value">上游字符串。</param>
    /// <returns>ISO-8601 本地时间字符串，或当前时间。</returns>
    public static string NormalizeTimestamp(string? value)
    {
        if (!string.IsNullOrWhiteSpace(value)
            && DateTime.TryParse(value.Trim(), CultureInfo.InvariantCulture, DateTimeStyles.None, out var parsed))
        {
            return parsed.ToString("yyyy-MM-ddTHH:mm:ss", CultureInfo.InvariantCulture);
        }

        return DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss", CultureInfo.InvariantCulture);
    }

    /// <summary>俱乐部 uid：与后端 <c>ClubResolver</c> 相同的规范化算法，保证跨语言一致。</summary>
    /// <param name="name">俱乐部名称。</param>
    /// <returns><c>name:&lt;slug&gt;</c>。</returns>
    public static string ClubUid(string name)
    {
        var normalized = NormalizeClubName(name);
        var slug = NonWord().Replace(normalized, "-").Trim('-');
        return slug.Length == 0 ? "name:unknown" : $"name:{slug}";
    }

    /// <summary>俱乐部名称归一化：去重音、去大小写、<c>&amp;</c> 归一、标点转空格、压缩空白。</summary>
    /// <param name="name">原始名称。</param>
    /// <returns>归一化名称。</returns>
    public static string NormalizeClubName(string name)
    {
        var decomposed = name.Normalize(NormalizationForm.FormKD);
        var builder = new StringBuilder(decomposed.Length);
        foreach (var ch in decomposed)
        {
            if (CharUnicodeInfo.GetUnicodeCategory(ch) == UnicodeCategory.NonSpacingMark)
            {
                continue;
            }

            builder.Append(ch);
        }

        var folded = builder.ToString().ToLowerInvariant().Replace("&", " and ", StringComparison.Ordinal);
        folded = NonWord().Replace(folded, " ");
        return Whitespace().Replace(folded, " ").Trim();
    }

    private static string StableScanId(GameIdentity game, string? generated, int players)
    {
        var seed = $"{game.AppId}|{game.Build}|{generated}|{players}";
        var bytes = System.Security.Cryptography.SHA256.HashData(Encoding.UTF8.GetBytes(seed));
        return "fmreader-" + Convert.ToHexString(bytes)[..16].ToLowerInvariant();
    }

    private static JsonObject ToJsonObject(IReadOnlyDictionary<string, bool> coverage)
    {
        var node = new JsonObject();
        foreach (var (key, value) in coverage)
        {
            node[key] = value;
        }

        return node;
    }

    [GeneratedRegex("[^0-9a-z\\u4e00-\\u9fff]+", RegexOptions.CultureInvariant)]
    private static partial Regex NonWord();

    [GeneratedRegex("\\s+", RegexOptions.CultureInvariant)]
    private static partial Regex Whitespace();

    private static IReadOnlyDictionary<string, string> LoadEmbeddedAttributes()
    {
        var assembly = typeof(UpstreamDumpMapper).Assembly;
        var name = assembly.GetManifestResourceNames()
            .FirstOrDefault(item => item.EndsWith("upstream-attributes.json", StringComparison.Ordinal));
        if (name is null)
        {
            return new Dictionary<string, string>(StringComparer.Ordinal);
        }

        using var stream = assembly.GetManifestResourceStream(name);
        if (stream is null)
        {
            return new Dictionary<string, string>(StringComparer.Ordinal);
        }

        using var document = JsonDocument.Parse(stream);
        return ParseAttributes(document.RootElement);
    }

    /// <summary>解析属性映射资源（测试直接复用）。</summary>
    /// <param name="root">JSON 根元素。</param>
    /// <returns>上游名 → 协议键。</returns>
    public static IReadOnlyDictionary<string, string> ParseAttributes(JsonElement root)
    {
        var result = new Dictionary<string, string>(StringComparer.Ordinal);
        if (!root.TryGetProperty("attributes", out var attributes) || attributes.ValueKind != JsonValueKind.Object)
        {
            return result;
        }

        foreach (var property in attributes.EnumerateObject())
        {
            if (property.Value.ValueKind == JsonValueKind.String && property.Value.GetString() is { } key)
            {
                result[property.Name] = key;
            }
        }

        return result;
    }

    /// <summary>解析资源里的 <c>unmapped</c> 与 <c>ignored_fields</c>。</summary>
    /// <param name="root">JSON 根元素。</param>
    /// <returns>已知不映射的属性名与已知不建模的字段名。</returns>
    public static (IReadOnlySet<string> Unmapped, IReadOnlySet<string> Ignored) ParseKnownKeys(JsonElement root)
    {
        static HashSet<string> Read(JsonElement element, string name)
        {
            var set = new HashSet<string>(StringComparer.Ordinal);
            if (element.TryGetProperty(name, out var array) && array.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in array.EnumerateArray())
                {
                    if (item.ValueKind == JsonValueKind.String && item.GetString() is { } text)
                    {
                        set.Add(text);
                    }
                }
            }

            return set;
        }

        return (Read(root, "unmapped"), Read(root, "ignored_fields"));
    }
}

/// <summary>游戏身份：版本、构建号、AppId。缺失值为 <c>null</c>。</summary>
/// <param name="Version">游戏版本，例如 <c>27.1</c>。</param>
/// <param name="Build">Steam 构建号。</param>
/// <param name="AppId">Steam AppId。</param>
public sealed record GameIdentity(string? Version, string? Build, string? AppId);
