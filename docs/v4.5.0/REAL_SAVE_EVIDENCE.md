# V4.5.0 真实 FM27 存档验收证据

- 生成时间（UTC）：2026-12-01T19:22:13.661327+00:00
- 运行脚本：`scripts/fmsave_real_save_probe.py`
- 总体状态：**PARTIALLY_VERIFIED**（真实文件与读取已验证；游戏界面/内存交叉验证与存档身份仍待完成）
- 总耗时：449.5 秒
- 证据 JSON（含完整样本与姓名，已 gitignore）：见本次运行输出的 `evidence_path`

> 本报告只记录**本机真实存档**的读取结果。合成测试数据不会出现在这里。

## A. 本机 FM27 实际 Build

- 游戏版本：`FM27`
- 写入该存档的 Build：`27.1.0+2505117`（build_number=2505117）
- fmsave 是否覆盖全部 reader 布局：`known_build=False`
- 游戏内日期：`2027-08-24`
- DB 版本：`27.0.0+0`；section 数：82

> `known_build=false` 表示 fmsave 对该 FM27 Build 并非全部 reader 都有专属布局，部分字段按“unconfirmed”读取；这不等于读取失败，但意味着字段含义仍需交叉验证。

## B. 自动发现的存档数量

- 扫描目录（去重后）：8 个
- 发现的 .fm/.sav 文件：4 个
  - `h***-埃弗顿.fm`：173,801,353 字节，mtime=2026-12-01T06:57:07.714967+00:00，来源=documents
  - `h***-北京国安.fm`：31,853,303 字节，mtime=2026-12-01T06:52:12.689500+00:00，来源=documents
  - `l***.fm`：173,812,011 字节，mtime=2026-12-01T04:09:58.095195+00:00，来源=documents（滚动备份）
  - `h***-大连英博.fm`：31,407,695 字节，mtime=2026-11-26T11:19:59.092279+00:00，来源=documents

## C. 当前存档身份识别结果

- 身份状态：`ambiguous`
- 游戏进程是否在运行：`True`
- 本次研究使用的文件：`h***-埃弗顿.fm`
- 该文件是否被游戏占用（只读独占探测）：`False`
- 置信度：`low`
  - 发现 3 个可加载存档，无法仅凭文件证据唯一确定当前存档
  - h***-埃弗顿.fm 比第二新的存档晚 295 秒写入，作为“最可能”候选

> **当前存档身份未验证**：存在多个可加载存档，且没有进程内证据（存档内部 ID / 会话）可以唯一确定游戏当前载入的是哪一个。本报告只把该文件当作“最可能候选”研究，不把任何历史存档当成当前存档。

## D. 是否成功安全复制存档

- 状态：`verified`
- 尝试次数：1
- 源文件大小：173,801,353 字节
- SHA-256：`244bdb01297321270b12427485a98c1e74f2e2cd109b9a3df4ea05aa9dfd249a`
- 快照时间（UTC）：2026-12-01T19:14:47.219576+00:00
- 复制前后源文件大小/mtime/哈希一致：是
  - 复制前后源文件状态与 SHA-256 完全一致

## E. fmsave 实际版本

- `fmsave==0.17.0`（PyPI 最新稳定版）

## F. fmsave 对该真实存档的验证结果

- 验证耗时：77.95 秒
- Reader 数量：37
- 失败/错误 reader：0
- 所有 reader 状态均为 `ok`
- fmsave 字段状态统计（verified/unconfirmed）：`{'unconfirmed': 870, 'verified': 70}`

| Reader | 状态 | 记录数 |
| --- | --- | ---: |
| ReaderValidation(reader='clubs', status='ok', record_count=32452, gates=(GateResult(name='clubs_minimum', observed=32452, minimum=5000, maximum=None, passed=True, applied=True), GateResult(name='team_lists_found', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='status_normal', observed=0.9989214840379638, minimum=0.98, maximum=None, passed=True, applied=True), GateResult(name='status_confirmation', observed=0.9969460468272819, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='affiliate_lists_found', observed=0.02514482928633058, minimum=0.005, maximum=None, passed=True, applied=True), GateResult(name='affiliate_teams_linked', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='reputation_found', observed=0.9989214840379638, minimum=0.9, maximum=None, passed=True, applied=True), GateResult(name='reputation_median', observed=1200, minimum=200, maximum=3000, passed=True, applied=True)), coverage={'uid': 1.0, 'name': 1.0, 'short_name': 1.0, 'nation_id': 0.9979354123012449, 'fa_nation_id': 1.0, 'city_id': 0.9752865770984839, 'teams': 1.0, 'parent_club_uid': 0.0279489707876248, 'parent_club_name': 0.0279489707876248, 'reputation': 0.9989214840379638, 'last_league_position': 0.9989214840379638, 'unique_id': 1.0, 'gender': 1.0, 'gender_code': 1.0}, anomalies={'unlinked_affiliate_teams': 0, 'extended_table_rows': 462, 'unanchored_table_rows': 4322, 'rejected_table_rows': 271, 'clubs_without_main_nation': 67, 'teamless_rows_without_main_nation': 269}, layout=None, reason=None) | ok | 32,452 |
| ReaderValidation(reader='players', status='ok', record_count=79535, gates=(GateResult(name='players_minimum', observed=79535, minimum=5000, maximum=None, passed=True, applied=True), GateResult(name='person_blocks', observed=0.9995850883258942, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='names_resolved', observed=1.0, minimum=0.995, maximum=None, passed=True, applied=True), GateResult(name='relation_sentinel', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='second_nation_qualifier', observed=1.0, minimum=0.995, maximum=None, passed=True, applied=True), GateResult(name='handling_above_finishing', observed=0.16788835104042246, minimum=0.1, maximum=0.3, passed=True, applied=True), GateResult(name='outfield_goalkeeper_block_low', observed=0.9997473045822103, minimum=0.8, maximum=None, passed=True, applied=True), GateResult(name='with_natural_position', observed=1.0, minimum=0.97, maximum=None, passed=True, applied=True), GateResult(name='height_in_range', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='height_median', observed=178, minimum=170, maximum=190, passed=True, applied=True), GateResult(name='age_median', observed=23, minimum=20, maximum=30, passed=True, applied=True), GateResult(name='aged_in_range', observed=0.9999245302004981, minimum=0.995, maximum=None, passed=True, applied=True), GateResult(name='condition_sharpness_in_range', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='join_date_valid', observed=0.8227824228327152, minimum=0.05, maximum=None, passed=True, applied=True), GateResult(name='world_not_above_current', observed=0.993826617212548, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='home_near_current', observed=0.9986798264914818, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='team_resolved', observed=1.0, minimum=0.98, maximum=None, passed=True, applied=True), GateResult(name='home_grown_club_refs_resolved', observed=1.0, minimum=0.98, maximum=None, passed=True, applied=True)), coverage={'uid': 1.0, 'unique_id': 0.9996102344879613, 'name': 0.9995850883258942, 'first_name': 0.9995850883258942, 'last_name': 0.9995599421638273, 'common_name': 0.14206324259759853, 'full_name': 0.9995599421638273, 'legal_name': 0.30677060413654367, 'birth_date': 0.9995850883258942, 'age': 0.9995850883258942, 'nation_id': 0.9995850883258942, 'second_nation_ids': 1.0, 'home_grown_nation_ids': 1.0, 'home_grown_club_uids': 1.0, 'home_grown_club_names': 1.0, 'height_cm': 1.0, 'ability_current': 1.0, 'ability_potential': 1.0, 'ability_potential_range_code': 0.0, 'reputation_bucket': 1.0, 'reputation_home': 1.0, 'reputation_current': 1.0, 'reputation_world': 1.0, 'club_uid': 0.8890551329603319, 'club_name': 0.8890551329603319, 'club_short_name': 0.8890551329603319, 'club_nation_id': 0.8890551329603319, 'club_fa_nation_id': 0.8890551329603319, 'club_reputation': 0.8889294021499968, 'club_last_league_position': 0.8889294021499968, 'team_id': 0.8890551329603319, 'team_slot': 0.8890551329603319, 'team_club_uid': 0.03810900861256051, 'team_club_name': 0.03810900861256051, 'club_join_date': 0.8227824228327152, 'natural_positions': 1.0, 'accomplished_positions': 1.0, 'personality_adaptability': 0.9995850883258942, 'personality_ambition': 0.9995850883258942, 'personality_loyalty': 0.9995850883258942, 'personality_pressure': 0.9995850883258942, 'personality_professionalism': 0.9995850883258942, 'personality_sportsmanship': 0.9995850883258942, 'personality_temperament': 0.9995850883258942, 'personality_controversy': 0.9995850883258942, 'attributes_crossing': 1.0, 'attributes_dribbling': 1.0, 'attributes_finishing': 1.0, 'attributes_heading': 1.0, 'attributes_long_shots': 1.0, 'attributes_marking': 1.0, 'attributes_off_the_ball': 1.0, 'attributes_passing': 1.0, 'attributes_penalty_taking': 1.0, 'attributes_tackling': 1.0, 'attributes_vision': 1.0, 'attributes_handling': 1.0, 'attributes_aerial_reach': 1.0, 'attributes_command_of_area': 1.0, 'attributes_communication': 1.0, 'attributes_kicking': 1.0, 'attributes_throwing': 1.0, 'attributes_anticipation': 1.0, 'attributes_decisions': 1.0, 'attributes_one_on_ones': 1.0, 'attributes_positioning': 1.0, 'attributes_reflexes': 1.0, 'attributes_first_touch': 1.0, 'attributes_technique': 1.0, 'attributes_flair': 1.0, 'attributes_corners': 1.0, 'attributes_teamwork': 1.0, 'attributes_work_rate': 1.0, 'attributes_long_throws': 1.0, 'attributes_eccentricity': 1.0, 'attributes_rushing_out': 1.0, 'attributes_punching': 1.0, 'attributes_acceleration': 1.0, 'attributes_free_kick_taking': 1.0, 'attributes_strength': 1.0, 'attributes_stamina': 1.0, 'attributes_pace': 1.0, 'attributes_jumping_reach': 1.0, 'attributes_leadership': 1.0, 'attributes_dirtiness': 1.0, 'attributes_balance': 1.0, 'attributes_bravery': 1.0, 'attributes_consistency': 1.0, 'attributes_aggression': 1.0, 'attributes_agility': 1.0, 'attributes_important_matches': 1.0, 'attributes_injury_proneness': 1.0, 'attributes_versatility': 1.0, 'attributes_natural_fitness': 1.0, 'attributes_determination': 1.0, 'attributes_composure': 1.0, 'attributes_concentration': 1.0, 'raw_attributes_crossing': 1.0, 'raw_attributes_dribbling': 1.0, 'raw_attributes_finishing': 1.0, 'raw_attributes_heading': 1.0, 'raw_attributes_long_shots': 1.0, 'raw_attributes_marking': 1.0, 'raw_attributes_off_the_ball': 1.0, 'raw_attributes_passing': 1.0, 'raw_attributes_penalty_taking': 1.0, 'raw_attributes_tackling': 1.0, 'raw_attributes_vision': 1.0, 'raw_attributes_handling': 1.0, 'raw_attributes_aerial_reach': 1.0, 'raw_attributes_command_of_area': 1.0, 'raw_attributes_communication': 1.0, 'raw_attributes_kicking': 1.0, 'raw_attributes_throwing': 1.0, 'raw_attributes_anticipation': 1.0, 'raw_attributes_decisions': 1.0, 'raw_attributes_one_on_ones': 1.0, 'raw_attributes_positioning': 1.0, 'raw_attributes_reflexes': 1.0, 'raw_attributes_first_touch': 1.0, 'raw_attributes_technique': 1.0, 'raw_attributes_flair': 1.0, 'raw_attributes_corners': 1.0, 'raw_attributes_teamwork': 1.0, 'raw_attributes_work_rate': 1.0, 'raw_attributes_long_throws': 1.0, 'raw_attributes_eccentricity': 1.0, 'raw_attributes_rushing_out': 1.0, 'raw_attributes_punching': 1.0, 'raw_attributes_acceleration': 1.0, 'raw_attributes_free_kick_taking': 1.0, 'raw_attributes_strength': 1.0, 'raw_attributes_stamina': 1.0, 'raw_attributes_pace': 1.0, 'raw_attributes_jumping_reach': 1.0, 'raw_attributes_leadership': 1.0, 'raw_attributes_dirtiness': 1.0, 'raw_attributes_balance': 1.0, 'raw_attributes_bravery': 1.0, 'raw_attributes_consistency': 1.0, 'raw_attributes_aggression': 1.0, 'raw_attributes_agility': 1.0, 'raw_attributes_important_matches': 1.0, 'raw_attributes_injury_proneness': 1.0, 'raw_attributes_versatility': 1.0, 'raw_attributes_natural_fitness': 1.0, 'raw_attributes_determination': 1.0, 'raw_attributes_composure': 1.0, 'raw_attributes_concentration': 1.0, 'left_foot': 1.0, 'right_foot': 1.0, 'raw_left_foot': 1.0, 'raw_right_foot': 1.0, 'positions_gk': 1.0, 'positions_sw': 1.0, 'positions_dl': 1.0, 'positions_dc': 1.0, 'positions_dr': 1.0, 'positions_dm': 1.0, 'positions_ml': 1.0, 'positions_mc': 1.0, 'positions_mr': 1.0, 'positions_aml': 1.0, 'positions_amc': 1.0, 'positions_amr': 1.0, 'positions_stc': 1.0, 'positions_wbl': 1.0, 'positions_wbr': 1.0, 'transfer_value': 0.6715785503237568, 'transfer_value_state': 1.0, 'raw_condition': 1.0, 'raw_match_sharpness': 1.0, 'traits': 1.0, 'traits_code': 1.0, 'trait_bits': 0.9995850883258942, 'on_loan': 0.8890551329603319, 'loan_parent_club_uid': 0.010913434337084303, 'loan_parent_club_name': 0.010913434337084303, 'loan_start': 0.010913434337084303, 'loan_end': 0.010913434337084303, 'contract_player_uid': 0.9531652731501854, 'contract_player_name': 0.9527503614760797, 'contract_club_uid': 0.9128685484377946, 'contract_club_name': 0.9128685484377946, 'contract_team_id': 0.9128685484377946, 'contract_wage': 0.9128685484377946, 'contract_start': 0.9526372037467782, 'contract_end': 0.8078204564028415, 'contract_end_source': 0.9531652731501854, 'contract_squad_status': 0.9128308291946942, 'contract_squad_status_code': 0.9128308291946942, 'contract_kind': 0.8880618595586849, 'contract_kind_code': 0.8880618595586849, 'contract_clauses': 0.9531652731501854, 'contract_on_loan': 0.8890551329603319, 'contract_loan_parent_club_uid': 0.010913434337084303, 'contract_loan_parent_club_name': 0.010913434337084303, 'contract_loan_start': 0.010913434337084303, 'contract_loan_end': 0.010913434337084303, 'contract_event_count': 0.9128308291946942, 'contract_chain': 0.9531652731501854, 'contract_chain_club_uids': 0.9531652731501854, 'contract_chain_club_names': 0.9531652731501854, 'contract_chain_club_uids_with_terms': 0.9531652731501854, 'contract_chain_club_names_with_terms': 0.9531652731501854, 'contract_unknown_money_a': 0.8880618595586849, 'contract_unknown_money_b': 0.8880618595586849, 'contract_unknown_money_c': 0.8880618595586849, 'contract_unknown_e2': 0.9128308291946942, 'contract_unknown_e8': 0.9128308291946942, 'contract_unknown_e12': 0.9128308291946942, 'contract_unknown_e16': 0.9128308291946942, 'contract_unknown_e20': 0.9128308291946942, 'contract_unknown_e24': 0.9128308291946942, 'contract_unknown_e37': 0.9128308291946942, 'contract_unknown_e38': 0.9128308291946942, 'contract_unknown_e39': 0.9128308291946942, 'contract_competition_bonuses': 0.9531652731501854, 'contract_award_bonuses': 0.9531652731501854, 'suspensions': 1.0, 'raw_morale': 1.0, 'morale': 1.0}, anomalies={'markerless_players': 1208, 'unresolved_teams': 0, 'edited_attribute_players': 0, 'home_grown_refs_to_extended_rows': 0, 'home_grown_refs_to_unanchored_rows': 4, 'home_grown_refs_to_rejected_rows': 0, 'home_grown_refs_out_of_range': 0, 'home_grown_refs_empty': 0, 'home_grown_refs_other': 0}, layout=None, reason=None) | ok | 79,535 |
| ReaderValidation(reader='contracts', status='ok', record_count=75810, gates=(GateResult(name='players_with_chain', observed=0.913396617841202, minimum=0.7, maximum=None, passed=True, applied=True), GateResult(name='no_contract_in_effect', observed=0.0005781381199498947, minimum=None, maximum=0.05, passed=True, applied=True), GateResult(name='date_marked_chain_records', observed=0.016598992629285197, minimum=None, maximum=0.05, passed=True, applied=True), GateResult(name='tails_parsed', observed=0.9460354127719365, minimum=0.7, maximum=None, passed=True, applied=True), GateResult(name='tails_without_clause_table', observed=0.0, minimum=None, maximum=0.001, passed=True, applied=True), GateResult(name='clause_terminator', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='contract_head', observed=0.8899923221185918, minimum=0.65, maximum=None, passed=True, applied=True), GateResult(name='past_dated_tail_ends', observed=0.0001304045438738843, minimum=None, maximum=0.05, passed=True, applied=True), GateResult(name='chain_teams_resolved', observed=0.9999880925447423, minimum=0.98, maximum=None, passed=True, applied=True)), coverage={'player_uid': 1.0, 'player_name': 0.9995647012267511, 'club_uid': 0.9577232555071891, 'club_name': 0.9577232555071891, 'team_id': 0.9577232555071891, 'wage': 0.9577232555071891, 'start': 0.9994459833795014, 'end': 0.8475135206437145, 'end_source': 1.0, 'squad_status': 0.9576836828914391, 'squad_status_code': 0.9576836828914391, 'kind': 0.9316976652156708, 'kind_code': 0.9316976652156708, 'clauses': 1.0, 'on_loan': 0.9327397440970848, 'loan_parent_club_uid': 0.011449676823638042, 'loan_parent_club_name': 0.011449676823638042, 'loan_start': 0.011449676823638042, 'loan_end': 0.011449676823638042, 'event_count': 0.9576836828914391, 'chain': 1.0, 'chain_club_uids': 1.0, 'chain_club_names': 1.0, 'chain_club_uids_with_terms': 1.0, 'chain_club_names_with_terms': 1.0, 'unknown_money_a': 0.9316976652156708, 'unknown_money_b': 0.9316976652156708, 'unknown_money_c': 0.9316976652156708, 'unknown_e2': 0.9576836828914391, 'unknown_e8': 0.9576836828914391, 'unknown_e12': 0.9576836828914391, 'unknown_e16': 0.9576836828914391, 'unknown_e20': 0.9576836828914391, 'unknown_e24': 0.9576836828914391, 'unknown_e37': 0.9576836828914391, 'unknown_e38': 0.9576836828914391, 'unknown_e39': 0.9576836828914391, 'competition_bonuses': 1.0, 'award_bonuses': 1.0}, anomalies={'past_dated_tail_ends': 9, 'unparsed_tails': 4532, 'tails_without_clause_table': 0, 'date_marked_chain_records': 1394, 'players_without_contract_in_effect': 42}, layout=None, reason=None) | ok | 75,810 |
| ReaderValidation(reader='suspensions', status='ok', record_count=462, gates=(GateResult(name='suspension_share_of_players', observed=0.005720751870245804, minimum=None, maximum=0.1, passed=True, applied=True), GateResult(name='issued_after_clock', observed=0.0, minimum=None, maximum=0.01, passed=True, applied=True), GateResult(name='suspension_scopes_known', observed=1.0, minimum=0.5, maximum=None, passed=True, applied=True), GateResult(name='suspension_entries_minimum', observed=462, minimum=1, maximum=None, passed=True, applied=True)), coverage={'player_uid': 1.0, 'player_name': 1.0, 'club_uid': 0.9329004329004329, 'club_name': 0.9329004329004329, 'scope': 1.0, 'scope_code': 1.0, 'competition_id': 0.4458874458874459, 'competition_name': 0.0, 'nation_id': 0.5238095238095238, 'issued_date': 1.0, 'unknown_e7': 1.0}, anomalies={'suspensions_after_clock': 0, 'nation_bans_dated_ahead': 0}, layout=None, reason=None) | ok | 462 |
| ReaderValidation(reader='managed_clubs', status='ok', record_count=1, gates=(), coverage={'club_uid': 1.0, 'club_name': 1.0, 'club_short_name': 1.0, 'manager_name': 0.0, 'manager_staff_uid': 1.0, 'balance': 1.0, 'scouting_budget': 0.0, 'scouting_budget_remaining': 0.0}, anomalies={'humans_without_club': 0, 'club_route_one_unresolved': 0, 'club_route_two_unresolved': 1}, layout=None, reason=None) | ok | 1 |
| ReaderValidation(reader='stages', status='ok', record_count=6508, gates=(GateResult(name='stage_rows_minimum', observed=6508, minimum=1000, maximum=None, passed=True, applied=True), GateResult(name='stage_walk_gaps', observed=0, minimum=None, maximum=8, passed=True, applied=True), GateResult(name='stage_ids_ascending', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='stage_rows_with_competition', observed=0.9746465888137676, minimum=0.9, maximum=None, passed=True, applied=True), GateResult(name='stage_trailing_sentinel', observed=0.9964658881376767, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='stage_table_tail_bytes', observed=558285, minimum=None, maximum=None, passed=True, applied=True)), coverage={'id': 1.0, 'competition_id': 0.9746465888137676, 'competition_name': 0.0, 'group_id': 0.4256299938537185, 'round': 0.4330055316533497, 'round_code': 0.4330055316533497, 'previous_stage_id': 1.0, 'unknown_s25': 1.0, 'unknown_s29': 1.0}, anomalies={'walk_gaps': 0, 'rejected_competition_ids': 1}, layout=None, reason=None) | ok | 6,508 |
| ReaderValidation(reader='competitions', status='ok', record_count=2365, gates=(GateResult(name='competitions_minimum', observed=2365, minimum=50, maximum=None, passed=True, applied=True), GateResult(name='competition_database_ids_mapped', observed=0.9276955602536998, minimum=0.85, maximum=None, passed=True, applied=True), GateResult(name='competition_database_id_conflicts', observed=0.0, minimum=None, maximum=0.001, passed=True, applied=True), GateResult(name='competition_names_within_database_ids', observed=0.0, minimum=None, maximum=1.0, passed=True, applied=True)), coverage={'id': 1.0, 'database_id': 0.9276955602536998, 'name': 0.0, 'stage_ids': 1.0}, anomalies={'database_id_conflicts': 0}, layout=None, reason=None) | ok | 2,365 |
| ReaderValidation(reader='nations', status='ok', record_count=251, gates=(GateResult(name='nation_tables_found', observed=1, minimum=1, maximum=1, passed=True, applied=True), GateResult(name='nation_database_id_copies', observed=1.0, minimum=1, maximum=1, passed=True, applied=True)), coverage={'nation_id': 1.0, 'database_id': 1.0}, anomalies={'tables_found': 1}, layout=None, reason=None) | ok | 251 |
| ReaderValidation(reader='fixtures', status='ok', record_count=75453, gates=(GateResult(name='fixtures_minimum', observed=75453, minimum=5000, maximum=None, passed=True, applied=True), GateResult(name='fixture_cluster_share', observed=0.9919803320931333, minimum=0.9, maximum=None, passed=True, applied=True), GateResult(name='fixture_strays_minimum', observed=610, minimum=100, maximum=None, passed=True, applied=True), GateResult(name='fixture_stage_resolved', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='fixture_club_teams_resolved', observed=0.9963800247146907, minimum=0.87, maximum=None, passed=True, applied=True), GateResult(name='fixture_stadiums_resolved', observed=1.0, minimum=0.998, maximum=None, passed=True, applied=True), GateResult(name='result_records_minimum', observed=28294, minimum=100, maximum=None, passed=True, applied=True), GateResult(name='results_joined', observed=0.9998939704530996, minimum=0.9, maximum=None, passed=True, applied=True), GateResult(name='results_for_unplayed', observed=0.0, minimum=None, maximum=0.01, passed=True, applied=True)), coverage={'stage_id': 1.0, 'competition_id': 1.0, 'competition_name': 0.0, 'round': 0.18726889586895154, 'round_code': 0.18726889586895154, 'round_index': 0.8658105045525029, 'date': 1.0, 'kick_off_time': 1.0, 'season_start_year': 0.8658105045525029, 'home_team_id': 1.0, 'home_club_uid': 0.9083270380236703, 'home_club_name': 0.9083270380236703, 'home_club_short_name': 0.9083270380236703, 'home_team_slot': 0.9083270380236703, 'away_team_id': 1.0, 'away_club_uid': 0.9083270380236703, 'away_club_name': 0.9083270380236703, 'away_club_short_name': 0.9083270380236703, 'away_team_slot': 0.9083270380236703, 'home_goals': 0.714590539806237, 'away_goals': 0.714590539806237, 'played': 1.0, 'is_neutral_venue': 0.80899367818377, 'stadium_uid': 0.9932275721309954, 'stadium_name': 0.001683167004625396, 'referee_id': 0.0, 'match_rules_template': 1.0, 'unknown_date2': 1.0, 'unknown_phase': 1.0, 'unknown_leg': 1.0, 'unknown_r39_42': 1.0, 'unknown_r47_54': 1.0, 'unknown_result_r22': 0.1074443693425046}, anomalies={'stray_records': 610, 'cache_records_excluded': 0, 'stray_clusters': 7, 'strays_without_a_copy': 0, 'fixtures_without_a_stage': 0, 'unresolved_stages': 0, 'unresolved_teams': 13834, 'stub_team_references': 13336, 'undated_fixtures': 0, 'bad_kick_off_slots': 0, 'neutral_venue_votes': 4695, 'unresolved_stadiums': 0, 'unjoined_results': 3, 'ambiguous_results': 40, 'score_disagreements': 0, 'scored_fixtures': 53918, 'summary_lists_found': 2177, 'summary_lists_decoded': 2177, 'summary_records': 10043, 'summary_invalid_scores': 0, 'summary_unjoined': 0, 'summary_ambiguous': 39, 'summary_for_unplayed': 0, 'summary_unsafe_keys': 0, 'summary_existing_disagreements': 0, 'summary_stage_conflicts': 0, 'summary_scored_fixtures': 8403, 'packet_score_records': 53917, 'packet_unsafe_scores': 0, 'packet_for_unplayed': 0, 'packet_stage_conflicts': 0, 'packet_summary_conflicts': 0, 'packet_existing_disagreements': 0, 'packet_scored_fixtures': 37408}, layout=None, reason=None) | ok | 75,453 |
| ReaderValidation(reader='officials', status='ok', record_count=2177, gates=(), coverage={'referee_id': 1.0, 'person_uid': 1.0, 'name': 1.0}, anomalies={}, layout=ReaderLayout(region='game_db', build='27.0.0+2486695', schema=4000, save_schema=4000), reason=None) | ok | 2,177 |
| ReaderValidation(reader='league_tables', status='ok', record_count=409, gates=(GateResult(name='table_blocks_minimum', observed=2704, minimum=120, maximum=None, passed=True, applied=True), GateResult(name='table_block_duplicates_minimum', observed=2541, minimum=100, maximum=None, passed=True, applied=True), GateResult(name='table_block_team_in_range', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='table_groups_resolved', observed=1.0, minimum=0.7, maximum=None, passed=True, applied=True), GateResult(name='double_round_robin_divisions', observed=25, minimum=5, maximum=None, passed=True, applied=True), GateResult(name='table_venue_calendar_agreement', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True)), coverage={'competition_id': 1.0, 'competition_name': 0.0, 'club_count': 1.0, 'rows': 1.0}, anomalies={'duplicate_blocks': 2541, 'superseded_blocks': 102, 'rejected_block_candidates': 252681, 'unresolved_groups': 0, 'blocks_outside_resolved_groups': 0, 'team_ids_out_of_range': 0, 'unresolved_teams': 461, 'unreadable_match_slots': 2455, 'in_sync_tables': 171, 'venue_slots_decided': 6170, 'started_calendar_divisions': 22}, layout=None, reason=None) | ok | 409 |
| ReaderValidation(reader='transfer_windows', status='ok', record_count=54, gates=(GateResult(name='transfer_windows_minimum', observed=54, minimum=10, maximum=None, passed=True, applied=True), GateResult(name='transfer_window_dates', observed=1.0, minimum=0.9, maximum=None, passed=True, applied=True)), coverage={'start_day': 1.0, 'start_month': 1.0, 'start_season_year_offset': 1.0, 'end_day': 1.0, 'end_month': 1.0, 'end_season_year_offset': 1.0, 'unknown_close_time': 1.0, 'unknown_window_type': 0.4074074074074074}, anomalies={'dated_records_without_a_closing_time': 1763, 'windows_with_unreadable_dates': 0}, layout=None, reason=None) | ok | 54 |
| ReaderValidation(reader='competition_rules', status='ok', record_count=476, gates=(GateResult(name='rules_markers_minimum', observed=476, minimum=20, maximum=None, passed=True, applied=True), GateResult(name='rules_fully_parsed', observed=0.884453781512605, minimum=0.8, maximum=None, passed=True, applied=True), GateResult(name='rules_linked_blocks_minimum', observed=300, minimum=90, maximum=None, passed=True, applied=True), GateResult(name='rules_link_round_dates', observed=0.9845425867507887, minimum=0.87, maximum=None, passed=True, applied=True)), coverage={'kind': 1.0, 'competition_id': 0.6302521008403361, 'competition_name': 0.0, 'fixtures_per_club': 0.9033613445378151, 'promotion_places': 0.9810924369747899, 'playoff_places': 0.9810924369747899, 'relegation_places': 0.9810924369747899, 'prize_money': 1.0, 'rounds': 1.0, 'unknown_promotion_byte2': 0.9810924369747899, 'unknown_tie_break_00': 0.9474789915966386, 'unknown_tie_break_01': 0.9474789915966386, 'unknown_tie_break_02': 0.9285714285714286, 'unknown_tie_break_03': 0.6995798319327731, 'unknown_tie_break_04': 0.3550420168067227, 'unknown_tie_break_05': 0.2710084033613445, 'unknown_tie_break_06': 0.09453781512605042, 'unknown_tie_break_07': 0.04201680672268908, 'unknown_tie_break_08': 0.03571428571428571, 'unknown_tie_break_09': 0.0, 'unknown_tie_break_10': 0.0, 'unknown_tie_break_11': 0.0, 'unknown_tie_break_12': 0.0, 'unknown_tie_break_13': 0.0, 'unknown_tie_break_14': 0.0, 'unknown_tie_break_15': 0.0}, anomalies={'blocks_not_fully_parsed': 55, 'blocks_without_a_doubled_quad': 9, 'blocks_without_a_run': 151, 'blocks_with_an_ambiguous_run': 25, 'linked_blocks_without_a_competition': 0, 'linked_round_shape': 192}, layout=None, reason=None) | ok | 476 |
| ReaderValidation(reader='player_match_stats', status='ok', record_count=7943, gates=(GateResult(name='per_match_competition_in_stage_space', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='per_match_minutes_in_range', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='per_match_rating_in_range', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='per_match_lists_complete', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True)), coverage={'player_uid': 1.0, 'player_name': 1.0, 'date': 1.0, 'competition_id': 1.0, 'opponent_team_id': 1.0, 'opponent_club_uid': 0.975701875865542, 'opponent_club_name': 0.975701875865542, 'opponent_club_short_name': 0.975701875865542, 'opponent_team_slot': 0.975701875865542, 'has_stats': 1.0, 'position': 0.5728314238952537, 'position_code': 0.5728314238952537, 'minutes': 0.5728314238952537, 'left_at_minute': 0.1708422510386504, 'goals': 0.5728314238952537, 'assists': 0.5728314238952537, 'rating': 0.525871836837467, 'passes_attempted': 0.5728314238952537, 'passes_completed': 0.5728314238952537, 'stats_in_range': 1.0, 'unknown_tag': 1.0, 'unknown_role_code': 0.5728314238952537, 'unknown_rating_raw': 0.04695958705778673, 'entered_at_minute': 0.17134583910361326}, anomalies={'records_without_statistics': 3393, 'unresolved_opponents': 193, 'competitions_outside_the_stage_table': 0, 'statistics_outside_their_ranges': 0, 'records_without_an_owner': 0, 'incomplete_match_lists': 0, 'history_slots': 79535, 'history_containing_null': 50788, 'history_null': 28056, 'history_empty': 30, 'history_nonempty': 661, 'history_unknown': 0}, layout=None, reason=None) | ok | 7,943 |
| ReaderValidation(reader='player_season_stats', status='ok', record_count=306209, gates=(GateResult(name='season_stats_records_keyed_to_players', observed=1.0, minimum=1, maximum=1, passed=True, applied=True), GateResult(name='season_stats_players_with_record', observed=1.0, minimum=1, maximum=1, passed=True, applied=True), GateResult(name='season_stats_overall_sums_competitions', observed=1.0, minimum=1, maximum=1, passed=True, applied=True), GateResult(name='season_stats_minutes_in_range', observed=1.0, minimum=1, maximum=1, passed=True, applied=True)), coverage={'player_uid': 1.0, 'player_name': 0.9996766914101153, 'kind': 1.0, 'team_id': 0.9185686900123772, 'club_uid': 0.9185686900123772, 'club_name': 0.9185686900123772, 'club_short_name': 0.9185686900123772, 'team_slot': 0.9185686900123772, 'starts': 1.0, 'substitute_appearances': 1.0, 'minutes': 1.0, 'rated_appearances': 1.0, 'average_rating': 0.5712307606895943, 'player_of_the_match': 1.0, 'goals': 1.0, 'assists': 1.0, 'expected_goals': 1.0, 'non_penalty_expected_goals': 1.0, 'expected_assists': 1.0, 'shots': 1.0, 'shots_on_target': 1.0, 'shots_outside_box': 1.0, 'goals_outside_box': 0.0, 'free_kick_shots': 1.0, 'penalties_taken': 1.0, 'penalties_scored': 1.0, 'passes_attempted': 1.0, 'passes_completed': 1.0, 'progressive_passes': 1.0, 'key_passes': 1.0, 'open_play_key_passes': 1.0, 'clear_cut_chances_created': 1.0, 'crosses_attempted': 1.0, 'crosses_completed': 1.0, 'open_play_crosses_attempted': 1.0, 'open_play_crosses_completed': 0.9076611072829343, 'dribbles': 1.0, 'offsides': 1.0, 'distance_km': 1.0, 'high_intensity_sprints': 1.0, 'aerial_challenges_attempted': 0.9076611072829343, 'headers_won': 0.9076611072829343, 'key_headers': 1.0, 'tackles_attempted': 1.0, 'tackles_completed': 1.0, 'key_tackles': 1.0, 'interceptions': 1.0, 'possession_won': 1.0, 'possession_lost': 1.0, 'pressures_attempted': 1.0, 'pressures_completed': 1.0, 'blocks': 0.9076611072829343, 'shots_blocked': 1.0, 'clearances': 0.9076611072829343, 'fouls_made': 1.0, 'fouls_against': 1.0, 'yellow_cards': 1.0, 'red_cards': 1.0, 'mistakes_leading_to_goal': 1.0, 'clean_sheets': 1.0, 'goals_allowed': 1.0, 'saves_held': 0.0923388927170658, 'saves_parried': 0.0923388927170658, 'saves_tipped': 0.0923388927170658, 'shots_on_target_faced': 0.0923388927170658, 'expected_goals_prevented': 1.0, 'minutes_since_last_goal': 0.03596236557384009, 'pass_completion_percent': 0.5914097887390638, 'cross_completion_percent': 0.2988547038134085, 'open_play_cross_completion_percent': 0.29145452942271455, 'headers_won_percent': 0.4033650219294665, 'tackle_completion_percent': 0.4582980905198737, 'shots_on_target_percent': 0.4223749138660196, 'conversion_percent': 0.4223749138660196, 'save_percent': 0.032935021504919844, 'expected_goals_per_shot': 0.4223749138660196, 'goals_per_90': 0.5917004398956268, 'assists_per_90': 0.5917004398956268, 'expected_goals_per_90': 0.5917004398956268, 'non_penalty_expected_goals_per_90': 0.5917004398956268, 'expected_assists_per_90': 0.5917004398956268, 'expected_goals_prevented_per_90': 0.5917004398956268, 'shots_per_90': 0.5917004398956268, 'shots_on_target_per_90': 0.5917004398956268, 'shots_outside_box_per_90': 0.5917004398956268, 'passes_attempted_per_90': 0.5917004398956268, 'passes_completed_per_90': 0.5917004398956268, 'progressive_passes_per_90': 0.5917004398956268, 'key_passes_per_90': 0.5917004398956268, 'open_play_key_passes_per_90': 0.5917004398956268, 'clear_cut_chances_created_per_90': 0.5917004398956268, 'crosses_attempted_per_90': 0.5917004398956268, 'crosses_completed_per_90': 0.5917004398956268, 'open_play_crosses_attempted_per_90': 0.5917004398956268, 'open_play_crosses_completed_per_90': 0.545434654108795, 'dribbles_per_90': 0.5917004398956268, 'distance_km_per_90': 0.5917004398956268, 'high_intensity_sprints_per_90': 0.5917004398956268, 'aerial_challenges_attempted_per_90': 0.545434654108795, 'headers_won_per_90': 0.545434654108795, 'headers_lost_per_90': 0.545434654108795, 'key_headers_per_90': 0.5917004398956268, 'tackles_completed_per_90': 0.5917004398956268, 'key_tackles_per_90': 0.5917004398956268, 'interceptions_per_90': 0.5917004398956268, 'possession_won_per_90': 0.5917004398956268, 'possession_lost_per_90': 0.5917004398956268, 'pressures_attempted_per_90': 0.5917004398956268, 'pressures_completed_per_90': 0.5917004398956268, 'blocks_per_90': 0.545434654108795, 'shots_blocked_per_90': 0.5917004398956268, 'clearances_per_90': 0.545434654108795, 'goals_allowed_per_90': 0.5917004398956268}, anomalies={'records_without_a_player': 0, 'records_repeating_a_key': 0, 'unresolved_teams': 24935}, layout=None, reason=None) | ok | 306,209 |
| ReaderValidation(reader='player_season_history', status='ok', record_count=209312, gates=(), coverage={'player_uid': 1.0, 'player_name': 1.0, 'kind': 1.0, 'team_id': 0.9402566503592723, 'club_uid': 0.9402566503592723, 'club_name': 0.9402566503592723, 'club_short_name': 0.9402566503592723, 'team_slot': 0.9402566503592723, 'starts': 1.0, 'substitute_appearances': 1.0, 'minutes': 1.0, 'rated_appearances': 1.0, 'average_rating': 0.6885510625286654, 'player_of_the_match': 1.0, 'goals': 1.0, 'assists': 1.0, 'expected_goals': 1.0, 'non_penalty_expected_goals': 1.0, 'expected_assists': 1.0, 'shots': 1.0, 'shots_on_target': 1.0, 'shots_outside_box': 1.0, 'goals_outside_box': 0.0, 'free_kick_shots': 1.0, 'penalties_taken': 1.0, 'penalties_scored': 1.0, 'passes_attempted': 1.0, 'passes_completed': 1.0, 'progressive_passes': 1.0, 'key_passes': 1.0, 'open_play_key_passes': 1.0, 'clear_cut_chances_created': 1.0, 'crosses_attempted': 1.0, 'crosses_completed': 1.0, 'open_play_crosses_attempted': 1.0, 'open_play_crosses_completed': 0.9063885491515059, 'dribbles': 1.0, 'offsides': 1.0, 'distance_km': 1.0, 'high_intensity_sprints': 1.0, 'aerial_challenges_attempted': 0.9063885491515059, 'headers_won': 0.9063885491515059, 'key_headers': 1.0, 'tackles_attempted': 1.0, 'tackles_completed': 1.0, 'key_tackles': 1.0, 'interceptions': 1.0, 'possession_won': 1.0, 'possession_lost': 1.0, 'pressures_attempted': 0.0, 'pressures_completed': 0.0, 'blocks': 0.9063885491515059, 'shots_blocked': 1.0, 'clearances': 0.9063885491515059, 'fouls_made': 1.0, 'fouls_against': 1.0, 'yellow_cards': 1.0, 'red_cards': 1.0, 'mistakes_leading_to_goal': 1.0, 'clean_sheets': 1.0, 'goals_allowed': 1.0, 'saves_held': 0.09361145084849411, 'saves_parried': 0.09361145084849411, 'saves_tipped': 0.09361145084849411, 'shots_on_target_faced': 0.09361145084849411, 'expected_goals_prevented': 1.0, 'minutes_since_last_goal': 0.0, 'season_year': 1.0, 'competition_reference': 1.0, 'pass_completion_percent': 0.7069542118942058, 'cross_completion_percent': 0.3866190184987005, 'open_play_cross_completion_percent': 0.37851628191408043, 'headers_won_percent': 0.4888730698669928, 'tackle_completion_percent': 0.5823698593487234, 'shots_on_target_percent': 0.5476226876624369, 'conversion_percent': 0.5476226876624369, 'save_percent': 0.041192096009784435, 'expected_goals_per_shot': 0.5476226876624369, 'goals_per_90': 0.7072313101972175, 'assists_per_90': 0.7072313101972175, 'expected_goals_per_90': 0.7072313101972175, 'non_penalty_expected_goals_per_90': 0.7072313101972175, 'expected_assists_per_90': 0.7072313101972175, 'expected_goals_prevented_per_90': 0.7072313101972175, 'shots_per_90': 0.7072313101972175, 'shots_on_target_per_90': 0.7072313101972175, 'shots_outside_box_per_90': 0.7072313101972175, 'passes_attempted_per_90': 0.7072313101972175, 'passes_completed_per_90': 0.7072313101972175, 'progressive_passes_per_90': 0.7072313101972175, 'key_passes_per_90': 0.7072313101972175, 'open_play_key_passes_per_90': 0.7072313101972175, 'clear_cut_chances_created_per_90': 0.7072313101972175, 'crosses_attempted_per_90': 0.7072313101972175, 'crosses_completed_per_90': 0.7072313101972175, 'open_play_crosses_attempted_per_90': 0.7072313101972175, 'open_play_crosses_completed_per_90': 0.6494180935636753, 'dribbles_per_90': 0.7072313101972175, 'distance_km_per_90': 0.7072313101972175, 'high_intensity_sprints_per_90': 0.7072313101972175, 'aerial_challenges_attempted_per_90': 0.6494180935636753, 'headers_won_per_90': 0.6494180935636753, 'headers_lost_per_90': 0.6494180935636753, 'key_headers_per_90': 0.7072313101972175, 'tackles_completed_per_90': 0.7072313101972175, 'key_tackles_per_90': 0.7072313101972175, 'interceptions_per_90': 0.7072313101972175, 'possession_won_per_90': 0.7072313101972175, 'possession_lost_per_90': 0.7072313101972175, 'pressures_attempted_per_90': 0.0, 'pressures_completed_per_90': 0.0, 'blocks_per_90': 0.6494180935636753, 'shots_blocked_per_90': 0.7072313101972175, 'clearances_per_90': 0.6494180935636753, 'goals_allowed_per_90': 0.7072313101972175}, anomalies={'unowned_archive_units': 8135, 'unowned_history_lists': 4236, 'players_without_history': 3032, 'unresolved_teams': 12505}, layout=None, reason=None) | ok | 209,312 |
| ReaderValidation(reader='stadiums', status='ok', record_count=33849, gates=(GateResult(name='stadium_rows_minimum', observed=33849, minimum=10000, maximum=None, passed=True, applied=True), GateResult(name='stadium_pitch_within_limits', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='stadium_owners_resolved', observed=0.9865127582017011, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='stadium_capacity_within_all_seater', observed=0.9999113710892493, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='stadium_home_grounds_owned', observed=0.6633093525179856, minimum=0.5, maximum=None, passed=True, applied=True)), coverage={'uid': 1.0, 'name': 0.0050518479127891515, 'total_capacity': 1.0, 'seated_capacity': 1.0, 'expansion_capacity': 1.0, 'capacity': 0.19064078702472748, 'owner_club_uid': 0.2398593754616089, 'owner_club_name': 0.2398593754616089, 'home_club_uids': 1.0, 'home_club_names': 1.0, 'pitch_length_dm': 1.0, 'pitch_width_dm': 1.0, 'pitch_min_length_dm': 1.0, 'pitch_min_width_dm': 1.0, 'pitch_max_length_dm': 1.0, 'pitch_max_width_dm': 1.0, 'built_date': 0.2747496233271293, 'rebuilt_date': 0.10139147389878578, 'unknown_u17': 1.0, 'unknown_u25': 1.0, 'unknown_b33': 1.0, 'unknown_date_58': 1.0, 'unknown_flags_156': 1.0}, anomalies={'walk_stopped_before_the_table_end': 0, 'named_rows': 171, 'unresolved_owners': 111, 'unset_capacities': 27396, 'clubs_with_home_ground': 1595}, layout=None, reason=None) | ok | 33,849 |
| ReaderValidation(reader='finances', status='ok', record_count=5413, gates=(GateResult(name='finance_net_identity', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='finance_balance_continuity', observed=0.9612542440583184, minimum=0.8, maximum=None, passed=True, applied=True), GateResult(name='finance_expenditure_split', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='finance_clubs_with_two_chains', observed=0, minimum=None, maximum=0, passed=True, applied=True), GateResult(name='finance_series_minimum', observed=406, minimum=1, maximum=None, passed=True, applied=True)), coverage={'club_uid': 1.0, 'club_name': 1.0, 'month': 1.0, 'balance': 1.0, 'transfer_budget_allocated': 1.0, 'transfer_budget_remaining': 1.0, 'wage_budget_weekly': 1.0, 'wage_payroll_weekly': 1.0, 'income_excluding_transfers': 1.0, 'net_transfers': 1.0, 'wage_bill': 1.0, 'net': 1.0, 'expenditure_excluding_transfers': 1.0, 'total_income': 1.0, 'total_expenditure': 1.0}, anomalies={'clubs_with_series': 406, 'balance_breaks': 194, 'opening_balance_steps': 0}, layout=None, reason=None) | ok | 5,413 |
| ReaderValidation(reader='sponsorships', status='ok', record_count=2201, gates=(GateResult(name='sponsor_lists_rejected', observed=0, minimum=None, maximum=0, passed=True, applied=True), GateResult(name='finance_clubs_with_sponsors', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='sponsor_clubs_minimum', observed=406, minimum=1, maximum=None, passed=True, applied=True)), coverage={'club_uid': 1.0, 'club_name': 1.0, 'kind': 1.0, 'kind_code': 1.0, 'start': 1.0, 'end': 1.0, 'total_value': 1.0, 'annual_value': 1.0, 'unknown_flag10': 1.0, 'unknown_u15': 1.0, 'unknown_b17': 1.0, 'unknown_enum18': 1.0, 'unknown_b19': 1.0, 'dates_reordered': 1.0}, anomalies={'sponsor_lists_rejected': 0, 'clubs_without_sponsors': 5, 'clubs_with_empty_sponsor_lists': 5, 'clubs_without_sponsor_lists': 0}, layout=None, reason=None) | ok | 2,201 |
| ReaderValidation(reader='affiliates', status='ok', record_count=171, gates=(GateResult(name='affiliate_members_resolved', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True),), coverage={'group_index': 1.0, 'club_uids': 1.0, 'club_names': 1.0}, anomalies={'unresolved_members': 0}, layout=None, reason=None) | ok | 171 |
| ReaderValidation(reader='job_vacancies', status='ok', record_count=243, gates=(GateResult(name='job_vacancy_tag', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True), GateResult(name='job_vacancy_dates_ordered', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='job_vacancy_advertised_ascending', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='job_vacancy_reserved_zero', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='job_vacancy_relative_dates_ordered', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True)), coverage={'team_id': 1.0, 'club_uid': 0.9958847736625515, 'club_name': 0.9958847736625515, 'team_slot': 0.9958847736625515, 'advertised_date': 1.0, 'competition_id': 0.9794238683127572, 'competition_name': 0.0, 'league_position': 0.9588477366255144, 'unknown_role': 1.0, 'unknown_advertised_slot': 1.0, 'unknown_date_12': 1.0, 'unknown_u20': 1.0, 'unknown_b24': 1.0}, anomalies={'unresolved_teams': 1, 'competitions_outside_the_competition_table': 1, 'without_competition': 5, 'without_league_position': 10, 'flagged': 55}, layout=None, reason=None) | ok | 243 |
| ReaderValidation(reader='staff', status='ok', record_count=20393, gates=(GateResult(name='staff_ability_signature', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='staff_preference_slots', observed=0.9999509611612397, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='staff_codes_in_set', observed=0.9997548058061985, minimum=0.98, maximum=None, passed=True, applied=True), GateResult(name='staff_block_40_in_range', observed=0.9999509611612397, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='staff_person_blocks', observed=0.9996077085274359, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='staff_minimum', observed=20393, minimum=1000, maximum=None, passed=True, applied=True), GateResult(name='staff_listed_contracted_here', observed=0.9382894736842106, minimum=0.6, maximum=None, passed=True, applied=True), GateResult(name='staff_unowned_tailed_contracts', observed=0, minimum=None, maximum=0, passed=True, applied=True)), coverage={'uid': 1.0, 'unique_id': 0.999901927131859, 'is_human_manager': 1.0, 'name': 0.9996077085274359, 'first_name': 0.9996077085274359, 'last_name': 0.9996077085274359, 'common_name': 0.09022703868974648, 'full_name': 0.9996077085274359, 'legal_name': 0.19742068356789094, 'birth_date': 0.9996077085274359, 'age': 0.9996077085274359, 'nation_id': 0.9996077085274359, 'club_uid': 1.0, 'club_name': 1.0, 'team_id': 0.9986269798460256, 'team_slot': 0.9986269798460256, 'job': 0.9986269798460256, 'job_code': 0.9986269798460256, 'listed_club_uid': 0.7453537978718188, 'listed_club_name': 0.7453537978718188, 'in_club_lists': 1.0, 'list_indexes': 1.0, 'has_contract': 1.0, 'wage': 0.8617172559211494, 'contract_start': 0.8617172559211494, 'contract_end': 0.8390133869465013, 'ability_current': 0.9999509635659295, 'ability_potential': 0.9999509635659295, 'ability_potential_range_code': 0.0, 'personality_adaptability': 0.9996077085274359, 'personality_ambition': 0.9996077085274359, 'personality_loyalty': 0.9996077085274359, 'personality_pressure': 0.9996077085274359, 'personality_professionalism': 0.9996077085274359, 'personality_sportsmanship': 0.9996077085274359, 'personality_temperament': 0.9996077085274359, 'personality_controversy': 0.9996077085274359, 'attributes_adaptability': 0.9996077085274359, 'attributes_goalkeeping': 0.9995096356592948, 'attributes_judging_player_ability': 0.9995096356592948, 'attributes_judging_player_potential': 0.9995096356592948, 'attributes_people_management': 0.9995586720933654, 'attributes_motivating': 0.9995586720933654, 'attributes_physiotherapy': 0.9995096356592948, 'attributes_tactical_knowledge': 0.9995096356592948, 'attributes_attacking': 0.9995096356592948, 'attributes_defending': 0.9995096356592948, 'attributes_fitness': 0.9995096356592948, 'attributes_possession': 0.9995096356592948, 'attributes_technical': 0.9995096356592948, 'attributes_tactical': 0.9995096356592948, 'attributes_analysing_data': 0.9995096356592948, 'attributes_sports_science': 0.9995096356592948, 'attributes_negotiating': 0.9995096356592948, 'attributes_judging_staff_ability': 0.9995096356592948, 'attributes_set_pieces': 0.9995096356592948, 'attributes_authority': 0.9995586720933654, 'attributes_working_with_youngsters': 0.9995586720933654, 'attributes_determination': 0.9995586720933654, 'preferences_attacking': 0.9999509635659295, 'preferences_business': 0.9999509635659295, 'preferences_directness': 0.9999509635659295, 'preferences_interference': 0.9999509635659295, 'preferences_patience': 0.9999509635659295, 'preferences_trigger_press': 0.9999509635659295, 'preferences_resources': 0.9999509635659295, 'preferences_buying_players': 0.9999509635659295, 'preferences_mind_games': 0.9999509635659295, 'preferences_flexibility': 0.9999509635659295, 'preferences_hardness_of_training': 0.9999509635659295, 'preferences_squad_rotation': 0.9999509635659295, 'preferences_tempo': 0.9999509635659295, 'preferences_width': 0.9999509635659295, 'unknown_entry_count': 0.9999509635659295, 'unknown_r4': 0.9999509635659295, 'unknown_r5': 0.9999509635659295, 'unknown_r6': 0.9999509635659295, 'unknown_r7': 0.9999509635659295, 'unknown_r8': 0.9999509635659295, 'unknown_r9': 0.9999509635659295, 'unknown_r10': 0.9999509635659295, 'unknown_r11': 0.9999509635659295, 'unknown_r12': 0.9999509635659295, 'unknown_preference_slot_2': 0.9999509635659295, 'unknown_preference_slot_4': 0.9999509635659295, 'unknown_preference_slot_5': 0.9999509635659295, 'unknown_preference_slot_7': 0.9999509635659295, 'unknown_preference_slot_8': 0.9999509635659295, 'unknown_preference_slot_12': 0.9999509635659295, 'unknown_preference_slot_13': 0.9999509635659295, 'unknown_preference_slot_16': 0.9999509635659295, 'unknown_preference_slot_17': 0.9999509635659295, 'unknown_preference_slot_18': 0.9999509635659295, 'unknown_preference_slot_19': 0.9999509635659295, 'unknown_preference_slot_20': 0.9999509635659295, 'unknown_contract_e36': 0.8617172559211494, 'unknown_contract_e37': 0.8617172559211494, 'unknown_contract_e38': 0.8617172559211494, 'unknown_contract_e39': 0.8617172559211494, 'unknown_contract_type': 0.8397979698916295, 'secondary_job': 0.019369391457853186, 'secondary_job_code': 0.019369391457853186, 'job_ratings_fitness_coach': 0.9431177364782033, 'job_ratings_goalkeeping_coach': 0.9432158093463443, 'job_ratings_set_piece_coach': 0.9977933604668269, 'job_ratings_loan_manager': 0.9989702348845192, 'job_ratings_physio': 0.9994605992252243, 'job_ratings_sports_scientist': 0.9908301868288139, 'job_ratings_director_of_football': 0.9994605992252243, 'job_ratings_technical_director': 0.9994605992252243, 'job_ratings_manager': 0.9994605992252243, 'job_ratings_assistant_manager': 0.9611141077820821, 'job_ratings_coach': 0.9660667876232041, 'job_ratings_head_of_youth_development': 0.9991173441867307, 'job_ratings_scout': 0.9432158093463443, 'job_ratings_chief_data_analyst': 0.9994605992252243}, anomalies={'untailed_hits': 191999, 'club_record_hits': 34807, 'ambiguous_headers': 0, 'unlocated_persons': 0, 'unresolved_contract_teams': 630, 'repeat_contracts': 0, 'merged_affiliate_pairs': 160, 'human_manager_missing': 0, 'non_staff_tailed_hits': 0, 'offer_records': 713}, layout=None, reason=None) | ok | 20,393 |
| ReaderValidation(reader='staff_lists', status='ok', record_count=4029, gates=(GateResult(name='staff_lists_fit', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True), GateResult(name='staff_list_ids_are_staff', observed=0.9995394736842105, minimum=0.99, maximum=None, passed=True, applied=True)), coverage={'club_uid': 1.0, 'club_name': 1.0, 'list_index': 1.0, 'staff_uids': 1.0, 'staff_names': 1.0}, anomalies={'player_values_in_lists': 31, 'unset_list_values': 0}, layout=None, reason=None) | ok | 4,029 |
| ReaderValidation(reader='injury_types', status='ok', record_count=93, gates=(GateResult(name='injury_type_entries_minimum', observed=93, minimum=20, maximum=None, passed=True, applied=True),), coverage={'id': 1.0, 'name': 1.0, 'unknown_flag': 1.0, 'unknown_second_id': 1.0}, anomalies={'match_entries': 165, 'entries_without_magic': 0, 'entries_tried': 1}, layout=None, reason=None) | ok | 93 |
| ReaderValidation(reader='injuries', status='ok', record_count=47871, gates=(GateResult(name='injury_log_lead_byte', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='injury_log_dates', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='injury_log_ascending', observed=0.9999785430747774, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='injury_log_teams_resolved', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='injury_log_recent_team_matches', observed=0.9719169719169719, minimum=0.75, maximum=None, passed=True, applied=True), GateResult(name='injury_typed_lead_byte', observed=1.0, minimum=0.999, maximum=None, passed=True, applied=True), GateResult(name='injury_typed_dates_near_clock', observed=0.9968379446640316, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='injury_typed_types_resolved', observed=0.8964426877470356, minimum=0.8, maximum=None, passed=True, applied=True)), coverage={'kind': 1.0, 'player_uid': 0.9896597104718932, 'player_name': 0.9891792525746277, 'date': 0.9999164421048233, 'team_id': 0.9735748156503937, 'club_uid': 0.9735748156503937, 'club_name': 0.9735748156503937, 'team_slot': 0.9735748156503937, 'type_id': 0.026425184349606234, 'type_name': 0.023688663282571912, 'cause': 0.9735748156503937, 'cause_code': 0.9735748156503937, 'severity': 0.9735748156503937, 'severity_code': 0.9735748156503937, 'unknown_r0': 1.0, 'unknown_r11': 0.026425184349606234, 'unknown_r12': 0.026425184349606234, 'unknown_hi7_date': 1.0}, anomalies={'window_a_rows': 2365, 'window_b_rows': 1870, 'list_0_entries': 94, 'list_1_entries': 1, 'list_2_entries': 0, 'log_rows_without_a_player': 494, 'typed_rows_without_a_player': 1, 'unresolved_log_teams': 0, 'untyped_rows': 131, 'undated_typed_rows': 4, 'typed_rows_far_from_the_clock': 0, 'typed_rows_over_a_week_old': 148}, layout=None, reason=None) | ok | 47,871 |
| ReaderValidation(reader='training', status='ok', record_count=4, gates=(GateResult(name='training_blocks_match_club_teams', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True), GateResult(name='training_week_steps', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True)), coverage={'team_id': 1.0, 'club_uid': 1.0, 'club_name': 1.0, 'team_slot': 1.0, 'weeks': 1.0, 'schedule_library': 0.0, 'coach_assignments': 1.0}, anomalies={'undated_weeks': 0, 'header_entries': 0, 'library_entries': 0, 'nonzero_block_trailers': 1}, layout=None, reason=None) | ok | 4 |
| ReaderValidation(reader='mentoring', status='ok', record_count=3, gates=(GateResult(name='mentoring_members_at_club', observed=1.0, minimum=0.9, maximum=None, passed=True, applied=True),), coverage={'team_id': 1.0, 'club_uid': 1.0, 'club_name': 1.0, 'team_slot': 1.0, 'group_number': 1.0, 'label': 1.0, 'member_uids': 1.0, 'member_names': 1.0}, anomalies={'members_without_a_player': 0, 'members_elsewhere': 0}, layout=None, reason=None) | ok | 3 |
| ReaderValidation(reader='tactics', status='ok', record_count=3, gates=(GateResult(name='tactics_manager_selector_matches', observed=1, minimum=1, maximum=1, passed=True, applied=True), GateResult(name='tactics_team_blocks_match_club', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True), GateResult(name='tactic_records_count_matching', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True), GateResult(name='tactic_slot_walks_complete', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True), GateResult(name='tactic_oop_index_permutations', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True), GateResult(name='tactic_selection_selectors_resolved', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='tactic_selection_selectors_at_club', observed=1.0, minimum=0.85, maximum=None, passed=True, applied=True)), coverage={'club_uid': 1.0, 'club_name': 1.0, 'team_id': 1.0, 'team_slot': 1.0, 'index': 1.0, 'name': 1.0, 'style_name': 1.0, 'mentality': 1.0, 'mentality_code': 1.0, 'slots': 1.0, 'unknown_team_instruction_00': 1.0, 'unknown_team_instruction_01': 1.0, 'unknown_team_instruction_02': 1.0, 'unknown_team_instruction_03': 1.0, 'unknown_team_instruction_04': 1.0, 'unknown_team_instruction_05': 1.0, 'unknown_team_instruction_06': 1.0, 'unknown_team_instruction_07': 1.0, 'unknown_team_instruction_08': 1.0, 'unknown_team_instruction_09': 1.0, 'unknown_team_instruction_10': 1.0, 'unknown_team_instruction_11': 1.0, 'unknown_team_instruction_12': 1.0, 'unknown_team_instruction_13': 1.0, 'unknown_team_instruction_14': 1.0, 'unknown_team_instruction_15': 1.0, 'unknown_team_instruction_16': 1.0, 'unknown_team_instruction_17': 1.0, 'unknown_team_instruction_18': 1.0, 'unknown_style_code': 1.0}, anomalies={'preset_tactics': 0, 'non_club_blocks': 0, 'tactic_blocks_count_mismatched': 0, 'unresolved_selectors': 0, 'empty_tactic_blocks': 1, 'flagged_tactic_counts': 0, 'missing_tactics': 0, 'unknown_signature_records': 3, 'signatures_after_routines': 0, 'unknown_signature_records_read': 3, 'unknown_signature_byte4_01': 3, 'unlisted_record_units': 189, 'unexpected_unit_separators': 0}, layout=None, reason=None) | ok | 3 |
| ReaderValidation(reader='set_pieces', status='ok', record_count=80, gates=(GateResult(name='set_piece_blocks_complete', observed=1.0, minimum=1.0, maximum=None, passed=True, applied=True),), coverage={'club_uid': 1.0, 'club_name': 1.0, 'team_id': 1.0, 'team_slot': 1.0, 'slot': 1.0, 'name': 0.0}, anomalies={'named_routines': 0}, layout=None, reason=None) | ok | 80 |
| ReaderValidation(reader='selections', status='ok', record_count=20, gates=(GateResult(name='selection_picks_resolved', observed=1.0, minimum=0.95, maximum=None, passed=True, applied=True), GateResult(name='selection_picks_at_club', observed=1.0, minimum=0.85, maximum=None, passed=True, applied=True)), coverage={'club_uid': 1.0, 'club_name': 1.0, 'team_id': 1.0, 'team_slot': 1.0, 'substitute': 1.0, 'slot': 1.0, 'player_uid': 1.0, 'player_name': 1.0}, anomalies={'unresolved_picks': 0}, layout=None, reason=None) | ok | 20 |
| ReaderValidation(reader='facilities', status='ok', record_count=406, gates=(GateResult(name='facility_byte_in_range', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='facility_unset_ratings', observed=0.0, minimum=None, maximum=0.1, passed=True, applied=True), GateResult(name='facility_clubs_minimum', observed=406, minimum=1, maximum=None, passed=True, applied=True)), coverage={'club_uid': 1.0, 'club_name': 1.0, 'corporate_facilities': 1.0, 'corporate_facilities_code': 1.0, 'academy_coaching': 1.0, 'academy_coaching_code': 1.0, 'youth_recruitment': 1.0, 'youth_recruitment_code': 1.0, 'training_stadium_uid': 0.8793103448275862}, anomalies={'clubs_without_a_rating': 0, 'ratings_out_of_range': 0, 'unset_ratings': 0}, layout=None, reason=None) | ok | 406 |
| ReaderValidation(reader='squad_planner', status='ok', record_count=81, gates=(), coverage={'season_offset': 1.0, 'slot': 1.0, 'player_uids': 1.0}, anomalies={}, layout=ReaderLayout(region='humans', build='27.0.0+2486695', schema=24, save_schema=24), reason=None) | ok | 81 |
| ReaderValidation(reader='board_requests', status='ok', record_count=0, gates=(), coverage={'club_uid': 0.0, 'kind': 0.0, 'kind_code': 0.0, 'status': 0.0, 'target_team_id': 0.0, 'requested_on': 0.0, 'started_on': 0.0, 'expected_completion_on': 0.0}, anomalies={}, layout=None, reason=None) | ok | 0 |
| ReaderValidation(reader='player_promises', status='ok', record_count=1, gates=(), coverage={'club_uid': 1.0, 'player_uid': 1.0, 'kind': 1.0, 'kind_code': 1.0, 'made_on': 1.0, 'deadline': 1.0, 'position': 0.0, 'position_code': 0.0, 'role': 0.0, 'role_code': 0.0}, anomalies={}, layout=None, reason=None) | ok | 1 |
| ReaderValidation(reader='transfer_offers', status='ok', record_count=0, gates=(GateResult(name='transfer_offer_people_unresolved', observed=0, minimum=None, maximum=0, passed=True, applied=True),), coverage={'id': 0.0, 'player_uid': 0.0, 'player_name': 0.0, 'buyer_team_id': 0.0, 'buyer_club_uid': 0.0, 'buyer_club_name': 0.0, 'seller_team_id': 0.0, 'seller_club_uid': 0.0, 'seller_club_name': 0.0, 'fee': 0.0, 'appearance_fees': 0.0, 'submitted_on': 0.0, 'transfer_date': 0.0, 'status': 0.0, 'status_code': 0.0, 'installment_fees': 0.0, 'international_appearance_fees': 0.0, 'next_sale_profit_percent': 0.0}, anomalies={'staff_bids_excluded': 0, 'unresolved_person_selectors': 0}, layout=None, reason=None) | ok | 0 |
| ReaderValidation(reader='loan_offers', status='ok', record_count=0, gates=(GateResult(name='loan_offer_people_unresolved', observed=0, minimum=None, maximum=0, passed=True, applied=True),), coverage={'id': 0.0, 'player_uid': 0.0, 'player_name': 0.0, 'borrower_team_id': 0.0, 'borrower_club_uid': 0.0, 'borrower_club_name': 0.0, 'lender_team_id': 0.0, 'lender_club_uid': 0.0, 'lender_club_name': 0.0, 'status': 0.0, 'status_code': 0.0, 'playing_monthly_fee': 0.0, 'unused_monthly_fee': 0.0}, anomalies={'staff_bids_excluded': 0, 'unresolved_person_selectors': 0}, layout=None, reason=None) | ok | 0 |
| ReaderValidation(reader='team_match_stats', status='ok', record_count=11430, gates=(GateResult(name='match_report_entries_decompressed', observed=1.0, minimum=1, maximum=1, passed=True, applied=True), GateResult(name='match_reports_framed', observed=1.0, minimum=0.99, maximum=None, passed=True, applied=True), GateResult(name='match_reports_with_trailing_walks', observed=11, minimum=0, maximum=0, passed=False, applied=True)), coverage={'competition_id': 1.0, 'home_team_id': 1.0, 'away_team_id': 1.0, 'date': 1.0, 'kick_off_time': 1.0, 'team_id': 1.0, 'is_home': 1.0, 'detailed_report': 1.0, 'players': 1.0, 'shots': 1.0, 'shots_on_target': 1.0, 'blocked_shots': 1.0, 'shots_outside_box': 1.0, 'clear_cut_chances': 1.0, 'woodwork': 1.0, 'fouls_made': 1.0, 'offsides': 1.0, 'yellow_cards': 1.0, 'red_cards': 1.0, 'crosses_attempted': 1.0, 'crosses_completed': 1.0, 'tackles_attempted': 1.0, 'tackles_completed': 1.0, 'aerial_challenges_attempted': 1.0, 'headers_won': 1.0, 'distance_km': 1.0, 'expected_goals': 1.0, 'non_penalty_expected_goals': 1.0, 'corners': 1.0, 'passes_attempted': 1.0, 'passes_completed': 1.0, 'final_third_passes': 1.0, 'progressive_passes': 0.14698162729658792, 'possession_percent': 1.0, 'ball_distribution_percent': 1.0}, anomalies={'index_entries': 5715, 'undecompressed_entries': 0, 'reports_without_header': 0, 'incomplete_reports': 0, 'reports_with_trailing_walks': 11, 'detailed_reports': 840, 'duplicate_keys': 0}, layout=ReaderLayout(region='match_stats_cfg', build='27.1.0+2505117', schema=6, save_schema=6), reason=None) | ok | 11,430 |

## G. 真实球员读取数量

- 球员表记录：**79,535**
- 俱乐部表记录：**32,452**

## H. 真实合同读取数量

- 合同表记录：**75,810**
- 有合同链的球员：**72,647**

## I. 有合同历史链的球员数量

- **72,647** / 75,810（95.8%）

## J. 合同链总记录数量

- 合同链记录总数：**83,981**
- 链长度分布：`{'1': 63666, '2': 7598, '3': 835, '4': 357, '5': 111, '6': 35, '7': 18, '8': 8, '9': 3, '10': 8, '11': 1, '12': 2, '15': 2, '17': 1, '20': 1, '22': 1}`
- 多条合同记录（链长 ≥ 2）的球员：**8,981**
- 曾效力于其他俱乐部（不同俱乐部 ≥ 2）的球员：**2,578**
- 有租借经历的球员：**868**
- 存在未来生效合同的球员：**4,053**
- 当前执教俱乐部球员：**70**（主教练俱乐部：`[{'club_uid': 649, 'club_name': '埃弗顿足球俱乐部'}]`）
- `event_count` 分布（前 20）：`{'0': 62591, '1': 5451, '10': 65, '2': 1977, '3': 1079, '4': 617, '5': 366, '6': 217, '7': 133, '8': 73, '9': 33, 'None': 45}`
- 同一天在多个俱乐部出现（交叠，不能判定为转会）的球员：**370**
- 合同链原始顺序与开始日期顺序不一致的球员：2,170

## K. 合同链字段完整性

| 字段 | 有值数量 | 占“有链球员”比例 |
| --- | ---: | ---: |
| player_uid | 72,647 | 100.0% |
| player_name | 72,614 | 100.0% |
| club_uid | 72,605 | 99.9% |
| club_name | 72,605 | 99.9% |
| wage | 72,605 | 99.9% |
| start | 72,605 | 99.9% |
| end | 64,129 | 88.3% |
| kind | 70,632 | 97.2% |
| clauses | 53,912 | 74.2% |
| event_count | 72,602 | 99.9% |
| loan_parent_club_uid | 868 | 1.2% |

- 链记录缺少俱乐部：1
- 链记录缺少开始日期：0
- 结束日期来源分布：`{'none': 11560, 'contract': 64127, 'player_record': 123}`
- 未知数值字段键分布：`{'e2': 72602, 'e8': 72602, 'e12': 72602, 'e16': 72602, 'e20': 72602, 'e24': 72602, 'e37': 72602, 'e38': 72602, 'e39': 72602, 'money_a': 70632, 'money_b': 70632, 'money_c': 70632}`
- 条款记录总数：246,698

## L. 真实球员样本检查结果

- 请求样本：100；实际样本：**100**；可用的有链球员总数：72,647
- 样本覆盖合同链记录：397；派生事件：`{'CLUB_CHANGED': 92, 'CONTRACT_RENEWED': 1, 'CONTRACT_STARTED': 84, 'LOAN_STARTED': 36, 'PRE_CONTRACT_SIGNED': 42, 'UNKNOWN_EVENT': 178}`
- 样本验证状态分布：`{'PARTIALLY_VERIFIED': 433}`
- 样本中所有事件的转会费均为 NULL：**True**
- 存在字段/一致性问题的人数：27 / 100
- 缺失字段计数：`{'clauses': 9, 'kind': 3, 'start': 1, 'end': 3, 'wage': 1, 'event_count': 1}`

| # | 球员 | UID | 当前俱乐部 | 链长 | 不同俱乐部 | 租借 | 派生事件 | 验证 | 问题 |
| ---: | --- | ---: | --- | ---: | ---: | --- | --- | --- | --- |
| 1 | Florian Miguel | 211502 | 图卢兹足球俱乐部 | 6 | 6 | False | UNKNOWN_EVENT×4, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×6 | 同日多俱乐部交叠（不判定为转会） |
| 2 | Olmo González | 1510185 | 利纳雷斯 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 3 | Matteo Darmian | 7990053 | 皇家根特足球俱乐部 | 3 | 3 | False | CONTRACT_STARTED×1, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×3 | 无 |
| 4 | Konan N'Dri | 12078947 | 乔西亚里亚足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 5 | Mikayil Faye | 12088468 | 雷恩足球俱乐部 | 3 | 3 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 6 | Armel Zohouri | 12093120 | 兰斯足球俱乐部 | 5 | 4 | True | CONTRACT_STARTED×1, CLUB_CHANGED×3, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×6 | 无 |
| 7 | Mohamed Ouédraogo | 12094904 | 南特足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 8 | Ibrahim Dosso | 12096098 | 阿斯顿维拉足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 9 | Nana Boateng | 13128291 | 布尔戈斯 | 7 | 7 | False | UNKNOWN_EVENT×5, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×7 | 同日多俱乐部交叠（不判定为转会） |
| 10 | Rominigue Kouamé | 13174577 | 蒙彼利埃足球俱乐部 | 3 | 3 | False | CONTRACT_STARTED×1, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×3 | 无 |
| 11 | Lamine Guèye | 13181735 | 奥尔良体育联盟 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 12 | Rudolph Ngombé | 13189348 | 加鲁阿棉花体育队 | 4 | 4 | False | UNKNOWN_EVENT×3, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×4 | 同日多俱乐部交叠（不判定为转会） |
| 13 | Esteban Andrada | 14022850 | 瓦赫达 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 14 | Aníbal Godoy | 14023026 | 格利维采皮亚斯特足球俱乐部 | 3 | 3 | False | UNKNOWN_EVENT×3 | PARTIALLY_VERIFIED×3 | 同日多俱乐部交叠（不判定为转会） |
| 15 | Lucas Mugni | 14023267 | 塞阿腊体育 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 16 | Lucas Romero | 14047193 | 高士路体育会 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 17 | Emanuel Brítez | 14047924 | 维多利亚埃斯波特 | 3 | 3 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×2 | PARTIALLY_VERIFIED×3 | 无 |
| 18 | Tomás Pochettino | 14077422 | 福塔雷萨体育 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 19 | Fabrizio Angileri | 14078688 | 科林蒂安保利斯塔 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 20 | Gabriel Rojas | 14080629 | 高士路体育会 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 21 | Emmanuel Martínez | 14110838 | 拉普拉塔大学生 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 22 | Alexis Soto | 14122209 | 国防与司法 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 23 | Marcos Ledesma | 14124402 | 国防与司法 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 24 | Nahuel Estévez | 14130475 | 巴勒莫足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 25 | Martín Payero | 14196664 | 沃特福德足球俱乐部 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 26 | Pío Bonacci | 14211885 | 阿门尼奥竞技俱乐部 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 27 | Gino Infantino | 14229525 | 佛罗伦萨足球俱乐部 | 5 | 5 | True | CONTRACT_STARTED×1, UNKNOWN_EVENT×3, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×6 | 同日多俱乐部交叠（不判定为转会） |
| 28 | Thiago Ojeda | 14248449 | 巴拉多利德 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 29 | Abiel Osorio | 14249530 | 埃尔切 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 30 | Leandro Espejo | 14254707 | 国防与司法 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 31 | Philipp Mwene | 16045723 | 阿尔梅利亚 | 3 | 3 | False | CONTRACT_STARTED×1, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×3 | 无 |
| 32 | Stefan Posch | 16146978 | 伯恩利足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 33 | Maximilian Ullmann | 16147458 | 勒阿弗尔足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 34 | Mert Müldür | 16184665 | 热那亚足球俱乐部 | 5 | 5 | False | UNKNOWN_EVENT×4, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×5 | 同日多俱乐部交叠（不判定为转会） |
| 35 | Simon Spari | 16191369 | 圣保利足球俱乐部 | 4 | 4 | True | CONTRACT_STARTED×1, CLUB_CHANGED×3, LOAN_STARTED×1 | PARTIALLY_VERIFIED×5 | 无 |
| 36 | Jusuf Gazibegović | 16191687 | 科隆第一足球俱乐部 | 3 | 3 | False | CONTRACT_STARTED×1, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×3 | 无 |
| 37 | Scott Kennedy | 16241896 | 桑普多利亚足球联盟俱乐部 | 5 | 5 | False | UNKNOWN_EVENT×3, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×5 | 同日多俱乐部交叠（不判定为转会） |
| 38 | Colin Eteleng | 16254093 | 维纳利尼安埃莱克特拉体育俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 39 | Karim Adeyemi | 16261482 | 巴塞罗那 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 40 | Marlon Mustapha | 16283625 | 里德足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 41 | Alex Sandro | 19066845 | 弗拉门戈竞赛会 | 3 | 3 | True | CONTRACT_STARTED×1, CLUB_CHANGED×2, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 42 | João Schmidt | 19102666 | 桑托斯足球俱乐部 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 43 | Jádson | 19180530 | 巴拉纳竞技 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 44 | Matheuzinho | 19245515 | 维多利亚埃斯波特 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 45 | Artur | 19261283 | 博塔弗戈足球竞赛会 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 46 | Caio Paulista | 19261655 | 帕尔梅拉斯体育协会 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 47 | Arthur Chaves | 19335675 | 霍芬海姆1899体操与体育协会 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 48 | Rhaldney | 19352597 | 阿达纳体育 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 49 | Danilo Santos | 19371901 | 博塔弗戈足球竞赛会 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 50 | Maurício | 19380454 | 帕尔梅拉斯体育协会 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 51 | Habraão | 19392637 | 巴拉纳竞技 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 52 | Gabriel Pec | 19397590 | 高士路体育会 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 53 | Luca Petrasso | 20046585 | 蒙特利尔足球俱乐部 | 2 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 54 | Dario Župarić | 24021130 | 哈波尔海发 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 55 | Duje Ćaleta-Car | 24039050 | 萨索洛体育联盟足球俱乐部 | 3 | 3 | True | CONTRACT_STARTED×1, CLUB_CHANGED×2, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 56 | Filip Krovinović | 24044137 | 格雷米奧阿雷格里港足球俱乐部 | 3 | 3 | True | CONTRACT_STARTED×1, CLUB_CHANGED×2, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 57 | Ivan Smolčić | 24061177 | 拉戈足球俱乐部 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 58 | Stefan Gartenmann | 27092170 | 桑普多利亚足球联盟俱乐部 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 59 | Oliver Christensen | 27137047 | 佛罗伦萨足球俱乐部 | 3 | 2 | True | CONTRACT_STARTED×1, CLUB_CHANGED×1, PRE_CONTRACT_SIGNED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 60 | Andy Yiadom | 28028950 | AFC温布尔登足球俱乐部 | 3 | 3 | True | CONTRACT_STARTED×1, CLUB_CHANGED×2, LOAN_STARTED×1 | PARTIALLY_VERIFIED×4 | 无 |
| 61 | Marcelo Grohe | 8835137 | 休斯敦迪纳摩足球俱乐部 | 3 | 1 | False | CONTRACT_STARTED×1, CONTRACT_RENEWED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×3 | 无 |
| 62 | Martín Ojeda | 14163140 | 奥兰多城足球俱乐部 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 63 | Tomás Chancalay | 14182816 | 明尼苏达联足球俱乐部 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 64 | Luis Valencia | 14207491 | 美洲虎队 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 65 | Gonzalo Luján | 14255170 | 迈阿密国际足球俱乐部 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 66 | Casemiro | 19061449 | 迈阿密国际足球俱乐部 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 67 | Gustavo Scarpa | 19138598 | 米内罗竞技俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 68 | Lucas Silva | 19152916 | 高士路体育会 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 69 | Gustavo Henrique | 19167521 | 科林蒂安保利斯塔 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 70 | Boschilia | 19202686 | 铁路工人体育俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 71 | Matheus Trindade | 19226744 | 铁路工人体育俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 72 | Patrick William | 19261512 | 富川1995足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 73 | Arthur Cabral | 19266241 | 科里蒂巴足球俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 74 | - | 19266710 | 科林蒂安保利斯塔 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 75 | Thiago Couto | 19290877 | 累西腓体育俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 76 | Alisson Safira | 19301388 | 尤文图德体育俱乐部 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 77 | Geraldo Lopes | 19325348 | 科林蒂安保利斯塔 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 78 | Demethryus | 19337923 | 华城足球俱乐部 | 3 | 3 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×2 | PARTIALLY_VERIFIED×3 | 无 |
| 79 | Djalma | 19338343 | 戈亚斯体育 | 2 | 2 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 80 | Manuel Sousa | 19350730 | 科林蒂安保利斯塔 | 2 | 1 | False | CONTRACT_STARTED×1, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×2 | 无 |
| 81 | Thomas Meunier | 18041006 | 皇家马洛卡 | 4 | 4 | False | UNKNOWN_EVENT×3, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×4 | 同日多俱乐部交叠（不判定为转会） |
| 82 | Casper De Norre | 18083867 | 皇家标准列日足球俱乐部 | 3 | 3 | False | UNKNOWN_EVENT×3 | PARTIALLY_VERIFIED×3 | 同日多俱乐部交叠（不判定为转会） |
| 83 | Toma Bašić | 24046837 | 皇家西斯帕里斯 | 4 | 4 | False | UNKNOWN_EVENT×3, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×4 | 同日多俱乐部交叠（不判定为转会） |
| 84 | Alejandro Rodríguez Gorrín | 28050054 | 塞哥维亚人体操足球俱乐部 | 4 | 4 | False | CONTRACT_STARTED×1, UNKNOWN_EVENT×3 | PARTIALLY_VERIFIED×4 | 同日多俱乐部交叠（不判定为转会） |
| 85 | John Lundstram | 28058228 | 博德鲁姆拜莱德博德鲁姆 | 3 | 3 | False | UNKNOWN_EVENT×3 | PARTIALLY_VERIFIED×3 | 同日多俱乐部交叠（不判定为转会） |
| 86 | Nick Tsaroulla | 28106874 | 卡莫里萨 | 4 | 4 | False | UNKNOWN_EVENT×4 | PARTIALLY_VERIFIED×4 | 同日多俱乐部交叠（不判定为转会） |
| 87 | Ellis Simms | 28116391 | 米尔沃尔足球俱乐部 | 6 | 6 | False | CONTRACT_STARTED×1, UNKNOWN_EVENT×4, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×6 | 同日多俱乐部交叠（不判定为转会） |
| 88 | Dimitris Nikolaou | 36103228 | 巴勒莫足球俱乐部 | 5 | 5 | True | CONTRACT_STARTED×1, UNKNOWN_EVENT×3, CLUB_CHANGED×1, LOAN_STARTED×1 | PARTIALLY_VERIFIED×6 | 同日多俱乐部交叠（不判定为转会） |
| 89 | Sotiris Alexandropoulos | 36141838 | 卡斯特隆 | 5 | 5 | None | UNKNOWN_EVENT×5 | PARTIALLY_VERIFIED×5 | 同日多俱乐部交叠（不判定为转会） |
| 90 | Alireza Jahanbakhsh | 37044625 | 鹿特丹精英队足球俱乐部 | 4 | 4 | False | CONTRACT_STARTED×1, UNKNOWN_EVENT×3 | PARTIALLY_VERIFIED×4 | 同日多俱乐部交叠（不判定为转会） |
| 91 | Murilo | 2002096267 | 淡水河谷公司 | 22 | 21 | False | CONTRACT_STARTED×1, UNKNOWN_EVENT×21 | PARTIALLY_VERIFIED×22 | 同日多俱乐部交叠（不判定为转会） |
| 92 | Eduardo | 2002096285 | 皮奥伊体育俱乐部 | 20 | 20 | None | UNKNOWN_EVENT×20 | PARTIALLY_VERIFIED×20 | 同日多俱乐部交叠（不判定为转会） |
| 93 | Bruno Wilson | 55041777 | 谢菲尔德联足球俱乐部 | 17 | 17 | False | UNKNOWN_EVENT×13, CLUB_CHANGED×4 | PARTIALLY_VERIFIED×17 | 同日多俱乐部交叠（不判定为转会） |
| 94 | Adeilson | 2000121620 | 图纳卢梭巴西人 | 15 | 15 | False | UNKNOWN_EVENT×13, CLUB_CHANGED×2 | PARTIALLY_VERIFIED×15 | 同日多俱乐部交叠（不判定为转会） |
| 95 | Lucas Duarte | 2002076591 | - | 15 | 15 | None | UNKNOWN_EVENT×14, PRE_CONTRACT_SIGNED×1 | PARTIALLY_VERIFIED×15 | 当前俱乐部未解析；缺少合同开始日期；同日多俱乐部交叠（不判定为转会） |
| 96 | Dani Granero | 2002098344 | 飓风体育协会 | 12 | 12 | False | CONTRACT_STARTED×1, UNKNOWN_EVENT×11 | PARTIALLY_VERIFIED×12 | 同日多俱乐部交叠（不判定为转会） |
| 97 | Fodé Sylla | 2002105880 | 飓风体育协会 | 12 | 12 | False | CONTRACT_STARTED×1, CLUB_CHANGED×3, UNKNOWN_EVENT×8 | PARTIALLY_VERIFIED×12 | 同日多俱乐部交叠（不判定为转会） |
| 98 | Deivão | 2000248797 | 皮奥伊体育俱乐部 | 11 | 11 | False | CONTRACT_STARTED×1, UNKNOWN_EVENT×6, CLUB_CHANGED×4 | PARTIALLY_VERIFIED×11 | 同日多俱乐部交叠（不判定为转会） |
| 99 | Arne Maier | 91151072 | 圣埃蒂安足球俱乐部 | 10 | 10 | False | CONTRACT_STARTED×1, UNKNOWN_EVENT×8, CLUB_CHANGED×1 | PARTIALLY_VERIFIED×10 | 同日多俱乐部交叠（不判定为转会） |
| 100 | Martín Tejón | 2000055622 | 里尔奥林匹克体育俱乐部 | 10 | 10 | False | CONTRACT_STARTED×1, CLUB_CHANGED×4, UNKNOWN_EVENT×5 | PARTIALLY_VERIFIED×10 | 同日多俱乐部交叠（不判定为转会） |

<details><summary>样本合同链明细（前 100 人）</summary>

### Florian Miguel（uid=211502）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 图卢兹足球俱乐部 | 2027-08-10 | 2030-06-30 | 5063.0 | True |
| 卡迪夫城足球俱乐部 | 2027-08-02 | 2030-06-30 | 6087.0 | True |
| 莱加内斯 | 2027-08-01 | 2030-06-30 | 5830.0 | True |
| 莱万特 | 2027-08-01 | 2030-06-30 | 5155.0 | True |
| 皇家马洛卡 | 2027-08-01 | 2030-06-30 | 7615.0 | True |
| 马拉加 | 2027-08-01 | 2030-06-30 | 5867.0 | True |

### Olmo González（uid=1510185）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 利纳雷斯 | 2027-07-01 | 2028-06-30 | 775.0 | True |
| 阿伦泰罗 | 2027-05-20 | 2028-06-30 | 775.0 | True |

### Matteo Darmian（uid=7990053）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 皇家根特足球俱乐部 | 2027-08-16 | 2029-06-30 | 16906.0 | True |
| 萨格勒布迪纳摩足球俱乐部 | 2027-08-12 | 2029-06-30 | 15622.0 | True |
| 特温特足球俱乐部 | 2027-08-12 | 2029-06-30 | 20462.0 | True |

### Konan N'Dri（uid=12078947）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 乔西亚里亚足球俱乐部 | 2027-07-31 | 2030-06-30 | 8787.0 | True |
| 马拉加 | 2027-07-23 | 2030-06-30 | 7980.0 | True |

### Mikayil Faye（uid=12088468）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 雷恩足球俱乐部 | 2024-08-26 | 2028-06-30 | 21145.0 | True |
| 布雷斯特足球俱乐部 | 2027-08-21 | - | 16916.0 | False |
| 圣埃蒂安足球俱乐部 | 2028-06-29 | 2032-06-30 | 21145.0 | True |

### Armel Zohouri（uid=12093120）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 兰斯足球俱乐部 | 2026-07-13 | 2029-06-30 | 1057.0 | True |
| 阿达纳体育 | 2027-07-26 | - | 951.0 | False |
| 阿达纳体育 | 2028-06-29 | 2031-06-30 | 4191.0 | True |
| 巴统迪纳摩 | 2027-07-20 | - | 951.0 | False |
| 第比利斯迪纳摩 | 2027-07-20 | - | 951.0 | False |

### Mohamed Ouédraogo（uid=12094904）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 南特足球俱乐部 | 2027-07-11 | 2032-06-30 | 32107.0 | True |
| 莱万特 | 2027-07-01 | 2030-06-30 | 20962.0 | True |

### Ibrahim Dosso（uid=12096098）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 阿斯顿维拉足球俱乐部 | 2027-01-01 | 2028-06-30 | 3085.0 | True |
| 格林斯比镇足球俱乐部 | 2027-08-22 | - | 2776.0 | False |

### Nana Boateng（uid=13128291）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 布尔戈斯 | 2027-07-03 | 2028-06-30 | 2515.0 | True |
| 卡斯特隆 | 2027-06-24 | 2028-06-30 | 1931.0 | True |
| 罗德兹足球俱乐部 | 2027-06-24 | 2028-06-30 | 2116.0 | True |
| 奥尔良体育联盟 | 2027-06-24 | 2028-06-30 | 3760.0 | True |
| 埃尔达人 | 2027-06-24 | 2028-06-30 | 2116.0 | True |
| 昂纳西足球俱乐部 | 2027-06-24 | 2028-06-30 | 2116.0 | True |
| 希洪竞技 | 2027-06-25 | 2028-06-30 | 2116.0 | True |

### Rominigue Kouamé（uid=13174577）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 蒙彼利埃足球俱乐部 | 2027-07-15 | 2030-06-30 | 6981.0 | True |
| 希洪竞技 | 2027-07-06 | 2030-06-30 | 8408.0 | True |
| 埃瓦尔 | 2027-07-07 | 2030-06-30 | 8025.0 | True |

### Lamine Guèye（uid=13181735）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 奥尔良体育联盟 | 2027-06-03 | 2028-06-30 | 1436.0 | True |
| 时代足球学院 | 2027-05-31 | 2029-06-30 | 473.0 | True |

### Rudolph Ngombé（uid=13189348）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 加鲁阿棉花体育队 | 2027-07-04 | 2028-06-30 | 1746.0 | True |
| 哥伦布 | 2027-06-30 | 2028-06-30 | 1465.0 | True |
| 迪亚拉 | 2027-06-30 | 2028-06-30 | 1788.0 | True |
| 杜尚别足球俱乐部 | 2027-06-30 | 2028-12-31 | 1468.0 | True |

### Esteban Andrada（uid=14022850）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 瓦赫达 | 2027-07-31 | 2028-06-30 | 19100.0 | True |
| 阿尔拉德沙特足球俱乐部 | 2027-07-24 | 2028-06-30 | 18902.0 | True |

### Aníbal Godoy（uid=14023026）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 格利维采皮亚斯特足球俱乐部 | 2027-06-30 | 2029-06-30 | 5240.0 | True |
| 华沙普洛克足球俱乐部 | 2027-06-30 | 2029-06-30 | 4756.0 | True |
| 维彻兹塔克拉库瓦足球俱乐部 | 2027-06-30 | 2029-06-30 | 4813.0 | True |

### Lucas Mugni（uid=14023267）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 塞阿腊体育 | 2026-07-02 | 2027-12-31 | 5079.0 | True |
| 圣胡安圣马丁竞技 | 2027-03-07 | - | 5079.0 | False |

### Lucas Romero（uid=14047193）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 高士路体育会 | 2024-01-08 | 2027-12-31 | 10594.0 | True |
| 博卡青年竞技俱乐部 | 2028-01-01 | 2028-12-31 | 24543.0 | True |

### Emanuel Brítez（uid=14047924）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 维多利亚埃斯波特 | 2026-07-08 | 2027-12-31 | 5189.0 | True |
| 塔耶雷斯科尔多瓦 | 2028-01-01 | 2028-12-31 | 2648.0 | True |
| 安东尼奥东巴戈多伊克鲁斯 | 2028-01-01 | 2028-12-31 | 2648.0 | True |

### Tomás Pochettino（uid=14077422）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 福塔雷萨体育 | 2027-07-08 | 2029-12-31 | 7805.0 | True |
| 普拉滕斯竞技 | 2027-02-19 | - | 9168.0 | False |

### Fabrizio Angileri（uid=14078688）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 科林蒂安保利斯塔 | 2026-12-23 | 2028-12-31 | 4325.0 | True |
| 博卡青年竞技俱乐部 | 2027-01-06 | - | 4325.0 | False |

### Gabriel Rojas（uid=14080629）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 高士路体育会 | 2026-06-18 | 2029-12-31 | 10246.0 | True |
| 阿韦亚内达竞技 | 2027-02-24 | - | 9221.0 | False |

### Emmanuel Martínez（uid=14110838）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 拉普拉塔大学生 | 2027-08-11 | 2029-12-31 | 15056.0 | True |
| 老虎竞技俱乐部 | 2027-08-08 | 2029-12-31 | 12659.0 | True |

### Alexis Soto（uid=14122209）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 国防与司法 | 2026-11-22 | 2028-12-31 | 1790.0 | True |
| 奥伊金斯 | 2027-07-07 | - | 0.0 | False |

### Marcos Ledesma（uid=14124402）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 国防与司法 | 2027-01-25 | 2030-12-31 | 12350.0 | True |
| 科尔多瓦中央研究竞技 | 2026-07-09 | - | 0.0 | False |

### Nahuel Estévez（uid=14130475）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 巴勒莫足球俱乐部 | 2026-07-01 | 2028-06-30 | 10895.0 | True |
| 阿达纳体育 | 2028-06-29 | 2030-06-30 | 8053.0 | True |

### Martín Payero（uid=14196664）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 沃特福德足球俱乐部 | 2026-07-13 | 2028-06-30 | 12000.0 | True |
| 拉普拉塔大学生 | 2027-02-05 | - | 9600.0 | False |

### Pío Bonacci（uid=14211885）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 阿门尼奥竞技俱乐部 | 2026-07-02 | 2028-12-31 | 411.0 | True |
| 基尔梅斯 | 2026-07-02 | - | 411.0 | False |

### Gino Infantino（uid=14229525）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 佛罗伦萨足球俱乐部 | 2023-08-03 | 2028-06-30 | 12224.0 | True |
| 萨斯菲尔德竞技 | 2027-08-21 | - | 11001.0 | False |
| 阿韦亚内达竞技 | 2027-08-18 | - | 11001.0 | False |
| 弗洛雷斯独立竞技 | 2027-08-18 | - | 11001.0 | False |
| 塔耶雷斯科尔多瓦 | 2027-08-18 | - | 11001.0 | False |

### Thiago Ojeda（uid=14248449）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 巴拉多利德 | 2026-07-10 | 2030-06-30 | 2921.0 | True |
| 塔耶雷斯科尔多瓦 | 2027-02-01 | - | 2628.0 | False |

### Abiel Osorio（uid=14249530）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 埃尔切 | 2026-01-11 | 2029-06-30 | 4123.0 | True |
| 特鲁瓦足球俱乐部 | 2027-08-08 | - | 3710.0 | False |
| 特鲁瓦足球俱乐部 | 2028-06-29 | 2031-06-30 | 3916.0 | True |

### Leandro Espejo（uid=14254707）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 国防与司法 | 2025-12-31 | 2028-12-31 | 198.0 | True |
| 布兰卡港奥林波 | 2026-07-01 | - | 198.0 | False |

### Philipp Mwene（uid=16045723）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 阿尔梅利亚 | 2027-08-21 | 2028-06-30 | 8318.0 | True |
| 福图纳锡塔德 | 2027-08-12 | 2029-06-30 | 8803.0 | True |
| 鹿特丹斯巴达足球俱乐部 | 2027-08-12 | 2029-06-30 | 10169.0 | True |

### Stefan Posch（uid=16146978）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 伯恩利足球俱乐部 | 2027-07-19 | 2030-06-30 | 31328.0 | True |
| 赫尔城足球俱乐部 | 2027-07-06 | 2029-06-30 | 19881.0 | True |

### Maximilian Ullmann（uid=16147458）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 勒阿弗尔足球俱乐部 | 2027-08-05 | 2029-06-30 | 6781.0 | True |
| 拉内罗西维琴察足球俱乐部 | 2027-07-28 | 2029-06-30 | 5989.0 | True |

### Mert Müldür（uid=16184665）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 热那亚足球俱乐部 | 2027-08-15 | 2031-06-30 | 16305.0 | True |
| 阿尔梅利亚 | 2027-08-07 | 2031-06-30 | 9713.0 | True |
| 莱加内斯 | 2027-08-07 | 2030-06-30 | 12056.0 | True |
| 希洪竞技 | 2027-08-07 | 2031-06-30 | 14553.0 | True |
| 乔西亚里亚足球俱乐部 | 2027-08-07 | 2031-06-30 | 16842.0 | True |

### Simon Spari（uid=16191369）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 圣保利足球俱乐部 | 2025-07-01 | 2028-06-30 | 3295.0 | True |
| 阿尔特阿赫 | 2027-08-20 | - | 2636.0 | False |
| 布劳威斯林茨足球俱乐部 | 2027-08-17 | - | 2965.0 | False |
| 格拉茨竞技体育1902 | 2027-08-17 | - | 2636.0 | False |

### Jusuf Gazibegović（uid=16191687）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 科隆第一足球俱乐部 | 2027-01-28 | 2031-06-30 | 18889.0 | True |
| 赫拉斯维罗纳足球俱乐部 | 2027-08-18 | - | 11333.0 | False |
| 比萨体育俱乐部 | 2027-08-18 | - | 11333.0 | False |

### Scott Kennedy（uid=16241896）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 桑普多利亚足球联盟俱乐部 | 2027-07-15 | 2030-06-30 | 6358.0 | True |
| 波鸿1848体育俱乐部 | 2027-07-06 | 2029-06-30 | 4814.0 | True |
| 奥斯纳布吕克体育俱乐部 | 2027-07-06 | 2029-06-30 | 5004.0 | True |
| 南蒂罗尔足球俱乐部 | 2027-07-06 | 2029-06-30 | 4261.0 | True |
| 帕多瓦足球俱乐部 | 2027-07-07 | 2029-06-30 | 5751.0 | True |

### Colin Eteleng（uid=16254093）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 维纳利尼安埃莱克特拉体育俱乐部 | 2027-07-04 | 2028-06-30 | 945.0 | True |
| 伊勒蒂森 | 2027-07-01 | 2029-06-30 | 456.0 | True |

### Karim Adeyemi（uid=16261482）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 巴塞罗那 | 2026-07-13 | 2031-06-30 | 206167.0 | True |
| 拜仁慕尼黑足球俱乐部 | 2028-06-29 | 2032-06-30 | 144316.0 | True |

### Marlon Mustapha（uid=16283625）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 里德足球俱乐部 | 2027-07-23 | 2029-06-30 | 7821.0 | True |
| 奥斯纳布吕克体育俱乐部 | 2027-07-20 | 2029-06-30 | 4997.0 | True |

### Alex Sandro（uid=19066845）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 弗拉门戈竞赛会 | 2026-08-14 | 2028-12-31 | 23838.0 | True |
| 皇家安特卫普足球俱乐部 | 2027-06-23 | - | 14302.0 | False |
| 阿格达姆卡拉巴赫 | 2027-06-20 | - | 16686.0 | False |

### João Schmidt（uid=19102666）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 桑托斯足球俱乐部 | 2024-01-11 | 2027-12-31 | 6450.0 | True |
| 纽约红牛足球俱乐部 | 2027-03-10 | - | 6450.0 | False |

### Jádson（uid=19180530）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 巴拉纳竞技 | 2026-01-01 | 2028-12-31 | 7533.0 | True |
| 尤文图德体育俱乐部 | 2027-02-20 | - | 7533.0 | False |
| 尤文图德体育俱乐部 | 2027-12-31 | 2029-12-31 | 4807.0 | True |

### Matheuzinho（uid=19245515）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 维多利亚埃斯波特 | 2025-07-23 | 2029-12-31 | 5561.0 | True |
| 戈亚斯体育 | 2027-08-15 | - | 5561.0 | False |
| 戈亚斯体育 | 2027-12-31 | 2031-12-31 | 5004.0 | True |

### Artur（uid=19261283）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 博塔弗戈足球竞赛会 | 2025-01-23 | 2029-12-31 | 12377.0 | True |
| 科林蒂安保利斯塔 | 2027-08-01 | - | 9901.0 | False |
| 科林蒂安保利斯塔 | 2027-12-31 | 2030-12-31 | 15992.0 | True |

### Caio Paulista（uid=19261655）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 帕尔梅拉斯体育协会 | 2024-01-03 | 2028-12-31 | 23176.0 | True |
| 米拉索尔足球俱乐部 | 2027-03-03 | - | 13905.0 | False |
| 米拉索尔足球俱乐部 | 2027-12-31 | 2030-12-31 | 12511.0 | True |

### Arthur Chaves（uid=19335675）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 霍芬海姆1899体操与体育协会 | 2025-07-17 | 2030-06-30 | 29654.0 | True |
| 博塔弗戈足球竞赛会 | 2026-07-13 | - | 29654.0 | False |
| 博塔弗戈足球竞赛会 | 2027-12-31 | 2032-12-31 | 29654.0 | True |

### Rhaldney（uid=19352597）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 阿达纳体育 | 2026-07-20 | 2030-06-30 | 22444.0 | True |
| 帕尔梅拉斯体育协会 | 2027-02-25 | - | 22444.0 | False |
| 帕尔梅拉斯体育协会 | 2027-12-31 | 2031-12-31 | 23351.0 | True |

### Danilo Santos（uid=19371901）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 博塔弗戈足球竞赛会 | 2025-07-18 | 2029-07-17 | 17687.0 | True |
| 伯恩利足球俱乐部 | 2027-08-18 | - | 17687.0 | False |
| 伯恩利足球俱乐部 | 2028-06-29 | 2032-06-30 | 56233.0 | True |

### Maurício（uid=19380454）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 帕尔梅拉斯体育协会 | 2024-07-08 | 2029-06-30 | 23176.0 | True |
| 巴伊亚体育俱乐部 | 2027-08-21 | - | 20858.0 | False |
| 巴伊亚体育俱乐部 | 2027-12-31 | 2031-12-31 | 17892.0 | True |

### Habraão（uid=19392637）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 巴拉纳竞技 | 2025-02-27 | 2028-02-27 | 2510.0 | True |
| 圣克鲁斯足球俱乐部 | 2027-03-03 | - | 2058.0 | False |

### Gabriel Pec（uid=19397590）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 高士路体育会 | 2026-07-06 | 2031-06-30 | 39730.0 | True |
| 富勒姆足球俱乐部 | 2027-07-04 | - | 39730.0 | False |

### Luca Petrasso（uid=20046585）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 蒙特利尔足球俱乐部 | 2026-07-13 | 2030-06-30 | 1922.0 | True |
| 纽约红牛足球俱乐部 | 2027-03-26 | - | 1922.0 | False |

### Dario Župarić（uid=24021130）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 哈波尔海发 | 2026-06-04 | 2028-05-31 | 2804.0 | True |
| 科罗拉多急流足球俱乐部 | 2027-02-20 | - | 2523.0 | False |
| 科罗拉多急流足球俱乐部 | 2027-12-31 | 2029-12-31 | 5357.0 | True |

### Duje Ćaleta-Car（uid=24039050）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 萨索洛体育联盟足球俱乐部 | 2026-07-13 | 2028-06-30 | 22921.0 | True |
| 拉科鲁尼亚 | 2027-07-11 | - | 18336.0 | False |
| 桑普多利亚足球联盟俱乐部 | 2027-07-03 | - | 20628.0 | False |

### Filip Krovinović（uid=24044137）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 格雷米奧阿雷格里港足球俱乐部 | 2026-07-13 | 2028-12-31 | 5339.0 | True |
| 斯普利特哈伊杜克 | 2027-07-12 | - | 4271.0 | False |
| 奥西耶克 | 2027-07-09 | - | 4271.0 | False |

### Ivan Smolčić（uid=24061177）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 拉戈足球俱乐部 | 2025-02-03 | 2031-06-30 | 15363.0 | True |
| 奥林匹克里昂 | 2027-07-11 | - | 12290.0 | False |
| 奥林匹克里昂 | 2028-06-29 | 2032-06-30 | 24422.0 | True |

### Stefan Gartenmann（uid=27092170）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 桑普多利亚足球联盟俱乐部 | 2026-07-01 | 2028-06-30 | 3577.0 | True |
| 布雷西亚联盟队 | 2027-07-09 | - | 3219.0 | False |
| 布雷西亚联盟队 | 2028-06-29 | 2030-06-30 | 3667.0 | True |

### Oliver Christensen（uid=27137047）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 佛罗伦萨足球俱乐部 | 2023-08-10 | 2028-06-30 | 10574.0 | True |
| 塞维利亚 | 2027-07-12 | - | 8459.0 | False |
| 塞维利亚 | 2028-06-29 | 2032-06-30 | 16886.0 | True |

### Andy Yiadom（uid=28028950）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| AFC温布尔登足球俱乐部 | 2026-11-07 | 2028-06-30 | 1151.0 | True |
| 阿桑特豪猪 | 2027-07-14 | - | 920.0 | False |
| 梅德亚马体育俱乐部 | 2027-07-11 | - | 1151.0 | False |

### Marcelo Grohe（uid=8835137）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 休斯敦迪纳摩足球俱乐部 | 2026-12-29 | 2027-12-31 | 4812.0 | True |
| 休斯敦迪纳摩足球俱乐部 | 2027-07-18 | - | 4812.0 | False |
| 休斯敦迪纳摩足球俱乐部 | 2027-12-06 | 2029-12-31 | 4682.0 | True |

### Martín Ojeda（uid=14163140）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 奥兰多城足球俱乐部 | 2026-01-15 | 2029-06-30 | 25375.0 | True |
| 奥兰多城足球俱乐部 | 2027-12-06 | 2031-12-31 | 25375.0 | True |

### Tomás Chancalay（uid=14182816）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 明尼苏达联足球俱乐部 | 2025-12-26 | 2028-06-30 | 18185.0 | True |
| 明尼苏达联足球俱乐部 | 2027-12-06 | 2029-12-31 | 17263.0 | True |

### Luis Valencia（uid=14207491）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 美洲虎队 | 2027-01-14 | 2030-12-31 | 55.0 | True |
| 美洲虎队 | 2028-11-19 | 2029-12-31 | 236.0 | True |

### Gonzalo Luján（uid=14255170）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 迈阿密国际足球俱乐部 | 2025-01-16 | 2027-12-31 | 13153.0 | True |
| 迈阿密国际足球俱乐部 | 2027-12-06 | 2032-12-31 | 13153.0 | True |

### Casemiro（uid=19061449）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 迈阿密国际足球俱乐部 | 2027-01-08 | 2027-12-31 | 46788.0 | True |
| 迈阿密国际足球俱乐部 | 2027-12-06 | 2028-12-31 | 32751.0 | True |

### Gustavo Scarpa（uid=19138598）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 米内罗竞技俱乐部 | 2024-01-01 | 2027-12-31 | 36419.0 | True |
| 卡迪夫城足球俱乐部 | 2028-01-01 | 2029-06-30 | 11381.0 | True |

### Lucas Silva（uid=19152916）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 高士路体育会 | 2024-12-31 | 2027-12-31 | 14898.0 | True |
| 蒙彼利埃足球俱乐部 | 2028-01-01 | 2029-06-30 | 6248.0 | True |

### Gustavo Henrique（uid=19167521）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 科林蒂安保利斯塔 | 2024-01-15 | 2027-12-31 | 28142.0 | True |
| 奥维多 | 2028-01-02 | 2029-06-30 | 24330.0 | True |

### Boschilia（uid=19202686）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 铁路工人体育俱乐部 | 2025-12-20 | 2027-12-31 | 5523.0 | True |
| 戈亚尼恩斯竞技俱乐部 | 2028-01-05 | 2029-12-31 | 4694.0 | True |

### Matheus Trindade（uid=19226744）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 铁路工人体育俱乐部 | 2026-01-01 | 2027-12-31 | 2169.0 | True |
| 勒芒足球俱乐部 | 2028-01-01 | 2030-06-30 | 2505.0 | True |

### Patrick William（uid=19261512）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 富川1995足球俱乐部 | 2026-01-15 | 2027-12-31 | 2256.0 | True |
| 南特足球俱乐部 | 2028-01-01 | 2030-06-30 | 8695.0 | True |

### Arthur Cabral（uid=19266241）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 科里蒂巴足球俱乐部 | 2027-08-19 | 2030-12-31 | 8565.0 | True |
| 戈亚尼恩斯竞技俱乐部 | 2027-12-31 | 2031-12-31 | 7425.0 | True |

### 未知（uid=19266710）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 科林蒂安保利斯塔 | 2027-01-14 | 2030-12-31 | 35.0 | True |
| 科林蒂安保利斯塔 | 2027-09-23 | 2029-12-31 | 447.0 | True |

### Thiago Couto（uid=19290877）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 累西腓体育俱乐部 | 2024-01-11 | 2027-12-31 | 4837.0 | True |
| 第戎足球俱乐部 | 2028-01-01 | 2030-06-30 | 2527.0 | True |

### Alisson Safira（uid=19301388）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 尤文图德体育俱乐部 | 2026-01-02 | 2027-12-31 | 7755.0 | True |
| 卡萨皮亚体育会 | 2028-01-04 | 2029-06-30 | 7709.0 | True |

### Geraldo Lopes（uid=19325348）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 科林蒂安保利斯塔 | 2027-01-14 | 2030-12-31 | 35.0 | True |
| 科林蒂安保利斯塔 | 2027-11-25 | 2030-12-31 | 273.0 | True |

### Demethryus（uid=19337923）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 华城足球俱乐部 | 2027-08-15 | 2029-12-31 | 2346.0 | True |
| 尼基沃洛斯 | 2028-01-02 | 2029-06-30 | 4314.0 | True |
| 金浦市民足球俱乐部 | 2028-01-16 | 2029-12-31 | 3553.0 | True |

### Djalma（uid=19338343）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 戈亚斯体育 | 2026-01-15 | 2027-12-31 | 6046.0 | True |
| 博塔弗戈（圣保罗州） | 2028-01-05 | 2028-12-31 | 1500.0 | True |

### Manuel Sousa（uid=19350730）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 科林蒂安保利斯塔 | 2027-01-14 | 2030-12-31 | 35.0 | True |
| 科林蒂安保利斯塔 | 2027-11-28 | 2030-12-31 | 318.0 | True |

### Thomas Meunier（uid=18041006）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 皇家马洛卡 | 2027-08-19 | 2029-06-30 | 36171.0 | True |
| 乌得勒支足球俱乐部 | 2027-08-12 | 2029-06-30 | 23833.0 | True |
| 科尼亚体育足球俱乐部 | 2027-08-12 | 2029-06-30 | 28210.0 | True |
| 萨罗尼加阿瑞斯竞技 | 2027-08-12 | 2029-06-30 | 23940.0 | True |

### Casper De Norre（uid=18083867）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 皇家标准列日足球俱乐部 | 2027-06-17 | 2030-06-30 | 12988.0 | True |
| 皇家韦斯特尔洛足球俱乐部 | 2027-06-17 | 2030-06-30 | 12180.0 | True |
| 皇家圣图尔登足球俱乐部 | 2027-06-17 | 2030-06-30 | 11138.0 | True |

### Toma Bašić（uid=24046837）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 皇家西斯帕里斯 | 2027-07-13 | 2029-06-30 | 28947.0 | True |
| 塞维利亚 | 2027-07-02 | 2030-06-30 | 21938.0 | True |
| 奥维多 | 2027-07-02 | 2030-06-30 | 28058.0 | True |
| 拉科鲁尼亚 | 2027-07-02 | 2030-06-30 | 26770.0 | True |

### Alejandro Rodríguez Gorrín（uid=28050054）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 塞哥维亚人体操足球俱乐部 | 2027-07-01 | 2028-06-30 | 1024.0 | True |
| 科尔内亚 | 2027-05-08 | 2028-06-30 | 977.0 | True |
| 科鲁克索 | 2027-07-01 | 2028-06-30 | 1013.0 | True |
| 耶克拉人 | 2027-07-01 | 2028-06-30 | 1022.0 | True |

### John Lundstram（uid=28058228）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 博德鲁姆拜莱德博德鲁姆 | 2027-06-21 | 2029-06-30 | 12255.0 | True |
| 班德尔马体育 | 2027-06-21 | 2029-06-30 | 11512.0 | True |
| 博卢体育 | 2027-06-21 | 2029-06-30 | 11971.0 | True |

### Nick Tsaroulla（uid=28106874）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 卡莫里萨 | 2027-06-11 | 2030-06-30 | 3752.0 | True |
| 阿里斯奥莫尼亚 29 | 2027-06-11 | 2030-06-30 | 3191.0 | True |
| 迪吉尼斯-伊普索纳 | 2027-06-11 | 2029-06-30 | 3251.0 | True |
| 阿拉季普和平 | 2027-06-11 | 2029-06-30 | 3251.0 | True |

### Ellis Simms（uid=28116391）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 米尔沃尔足球俱乐部 | 2027-08-17 | 2031-06-30 | 28442.0 | True |
| 兰斯足球俱乐部 | 2027-07-01 | 2030-06-30 | 13935.0 | True |
| 谢菲尔德联足球俱乐部 | 2027-08-09 | 2031-06-30 | 18179.0 | True |
| 拉内罗西维琴察足球俱乐部 | 2027-08-09 | 2031-06-30 | 10609.0 | True |
| 奥维多 | 2027-08-09 | 2032-06-30 | 22427.0 | True |
| 萨索洛体育联盟足球俱乐部 | 2027-08-09 | 2030-06-30 | 20354.0 | True |

### Dimitris Nikolaou（uid=36103228）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 巴勒莫足球俱乐部 | 2024-07-14 | 2028-06-30 | 3934.0 | True |
| 克里特 | 2027-08-21 | - | 3934.0 | False |
| 雅典无畏1923 | 2027-08-18 | - | 3934.0 | False |
| 特里波利阿斯泰拉斯足球俱乐部 | 2027-08-18 | - | 3934.0 | False |
| 赫拉克勒斯足球俱乐部 | 2027-08-18 | - | 3147.0 | False |

### Sotiris Alexandropoulos（uid=36141838）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 帕多瓦足球俱乐部 | 2027-08-17 | 2030-06-30 | 7760.0 | True |
| 莱加内斯 | 2027-08-17 | 2030-06-30 | 9415.0 | True |
| 卡斯特隆 | 2027-08-17 | 2031-06-30 | 9641.0 | True |
| 南蒂罗尔足球俱乐部 | 2027-08-17 | 2029-06-30 | 6192.0 | True |
| 布尔戈斯 | 2027-08-17 | 2031-06-30 | 7373.0 | True |

### Alireza Jahanbakhsh（uid=37044625）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 鹿特丹精英队足球俱乐部 | 2027-05-28 | 2029-06-30 | 4159.0 | True |
| 兹林 | 2027-07-01 | 2028-06-30 | 3708.0 | True |
| 帕尔杜比采 | 2027-07-01 | 2028-06-30 | 3740.0 | True |
| 罗达JC足球俱乐部 | 2027-07-01 | 2028-06-30 | 2786.0 | True |

### Murilo（uid=2002096267）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 淡水河谷公司 | 2027-08-15 | 2027-12-31 | 35.0 | True |
| 独立足球俱乐部 | 2027-09-06 | 2028-12-31 | 263.0 | True |
| 淡水河谷公司 | 2027-09-06 | 2027-12-31 | 299.0 | True |
| 珀提瓜文体会 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 圣雷蒙多体育俱乐部（罗赖马州） | 2027-09-06 | 2028-12-31 | 269.0 | True |
| 皮奥伊体育俱乐部 | 2027-09-06 | 2028-12-31 | 269.0 | True |
| 索利默伊斯公主体育俱乐部 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 阿拉瓜伊纳足球竞赛会 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 瓦尔扎-格兰德工人体育俱乐部 | 2027-09-06 | 2029-12-31 | 265.0 | True |
| 弗鲁米嫩塞体育俱乐部（皮奥伊州） | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 科鲁里皮竞技会 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 科斯塔里卡体育俱乐部 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 伊瓜苏 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 加尔韦斯竞技俱乐部 | 2027-09-06 | 2028-12-31 | 269.0 | True |
| 克鲁贝 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 圣克鲁斯足球俱乐部（北里奥格兰德州） | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 卡塔拉纳体育会 | 2027-09-06 | 2028-12-31 | 269.0 | True |
| 波尔图韦尔霍体育俱乐部 | 2027-09-06 | 2028-12-31 | 269.0 | True |
| 维多利亚港竞技会 | 2027-09-06 | 2027-12-31 | 273.0 | True |
| 马圭里大西洋体育协会 | 2027-09-06 | 2028-12-31 | 269.0 | True |
| 马托格罗索普里马韦拉竞技俱乐部 | 2027-09-06 | 2028-12-31 | 269.0 | True |
| 波尔图体育俱乐部 | 2027-09-06 | 2028-12-31 | 269.0 | True |

### Eduardo（uid=2002096285）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 独立足球俱乐部 | 2027-08-17 | 2028-12-31 | 292.0 | True |
| 娱乐工人工会 | 2027-08-17 | 2028-12-31 | 296.0 | True |
| 珀提瓜文体会 | 2027-08-17 | 2027-12-31 | 304.0 | True |
| 圣雷蒙多体育俱乐部（罗赖马州） | 2027-08-17 | 2028-12-31 | 301.0 | True |
| 皮奥伊体育俱乐部 | 2027-08-17 | 2029-12-31 | 301.0 | True |
| 索利默伊斯公主体育俱乐部 | 2027-08-17 | 2027-12-31 | 303.0 | True |
| 阿拉瓜伊纳足球竞赛会 | 2027-08-17 | 2027-12-31 | 305.0 | True |
| 科鲁里皮竞技会 | 2027-08-17 | 2027-12-31 | 305.0 | True |
| 科斯塔里卡体育俱乐部 | 2027-08-17 | 2027-12-31 | 305.0 | True |
| 伊瓜苏 | 2027-08-17 | 2027-12-31 | 305.0 | True |
| 伊瓜图体育会 | 2027-08-17 | 2029-12-31 | 296.0 | True |
| 克鲁贝 | 2027-08-17 | 2027-12-31 | 305.0 | True |
| 圣克鲁斯足球俱乐部（北里奥格兰德州） | 2027-08-17 | 2027-12-31 | 305.0 | True |
| 乌迈塔体育俱乐部 | 2027-08-17 | 2028-12-31 | 301.0 | True |
| 卡塔拉纳体育会 | 2027-08-17 | 2029-12-31 | 294.0 | True |
| 国家体育足球俱乐部 | 2027-08-17 | 2028-12-31 | 288.0 | True |
| 维多利亚港竞技会 | 2027-08-17 | 2027-12-31 | 298.0 | True |
| 马圭里大西洋体育协会 | 2027-08-17 | 2029-12-31 | 301.0 | True |
| 塞拉布兰卡体育俱乐部 | 2027-08-17 | 2028-12-31 | 298.0 | True |
| 波尔图体育俱乐部 | 2027-08-17 | 2028-12-31 | 301.0 | True |

### Bruno Wilson（uid=55041777）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 谢菲尔德联足球俱乐部 | 2027-07-20 | 2030-06-30 | 12619.0 | True |
| 普雷斯顿足球俱乐部 | 2027-07-06 | 2030-06-30 | 5616.0 | True |
| 女王公园巡游者足球俱乐部 | 2027-07-06 | 2029-06-30 | 6020.0 | True |
| 勒阿弗尔足球俱乐部 | 2027-07-06 | 2030-06-30 | 6255.0 | True |
| 勒芒足球俱乐部 | 2027-07-06 | 2029-06-30 | 3957.0 | True |
| 蒙彼利埃足球俱乐部 | 2027-07-06 | 2030-06-30 | 4381.0 | True |
| 图卢兹足球俱乐部 | 2027-07-06 | 2030-06-30 | 9846.0 | True |
| 克雷莫纳体育联盟足球俱乐部 | 2027-07-06 | 2030-06-30 | 6299.0 | True |
| 帕多瓦足球俱乐部 | 2027-07-06 | 2029-06-30 | 5494.0 | True |
| 拉古纳足球俱乐部 | 2027-07-06 | 2030-06-30 | 16320.0 | True |
| 埃瓦尔 | 2027-07-06 | 2030-06-30 | 7923.0 | True |
| 特鲁瓦足球俱乐部 | 2027-07-06 | 2030-06-30 | 4748.0 | True |
| 洛里昂足球俱乐部 | 2027-07-06 | 2030-06-30 | 5983.0 | True |
| 布尔戈斯 | 2027-07-06 | 2029-06-30 | 4013.0 | True |
| 桑普多利亚足球联盟俱乐部 | 2027-07-07 | 2030-06-30 | 5566.0 | True |
| 乔西亚里亚足球俱乐部 | 2027-07-07 | 2030-06-30 | 6247.0 | True |
| 莱万特 | 2027-07-10 | 2030-06-30 | 12493.0 | True |

### Adeilson（uid=2000121620）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 图纳卢梭巴西人 | 2027-08-02 | 2029-12-31 | 285.0 | True |
| 工人足球俱乐部 | 2027-07-24 | 2029-12-31 | 285.0 | True |
| 马瑙拉电竞俱乐部 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 格雷米奥休闲佩古梅诺斯 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 波尔图韦尔霍体育俱乐部 | 2027-07-23 | 2028-12-31 | 285.0 | True |
| 卡塔拉纳体育会 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 伊瓜图体育会 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 卡皮沙巴皇家西北足球俱乐部 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 拉加尔图足球俱乐部 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 瓦尔扎-格兰德工人体育俱乐部 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 火车体育俱乐部 | 2027-07-23 | 2028-12-31 | 285.0 | True |
| 巴纳伊巴体育俱乐部 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 维多利亚 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 米克斯多体育俱乐部 | 2027-07-23 | 2029-12-31 | 285.0 | True |
| 马托格罗索普里马韦拉竞技俱乐部 | 2027-07-23 | 2028-12-31 | 285.0 | True |

### Lucas Duarte（uid=2002076591）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 贝加莫足球俱乐部 | 2029-11-16 | 2030-06-30 | 387.0 | True |
| 维拉诺瓦足球俱乐部 | 2027-11-16 | 2029-12-31 | 89.0 | True |
| 维多利亚-达孔基斯塔第一步体育俱乐部 | 2027-11-16 | 2028-12-31 | 269.0 | True |
| 伊图皮兰加体育俱乐部 | 2027-11-16 | 2028-12-31 | 435.0 | True |
| 维拉新星 | 2027-11-16 | 2028-12-31 | 267.0 | True |
| 戈亚尼亚体育俱乐部 | 2027-11-16 | 2028-12-31 | 499.0 | True |
| 巴拉乌纳斯文化体育会俱乐部 | 2027-11-16 | 2028-12-31 | 488.0 | True |
| 阿克雷阿诺竞技 | 2027-11-16 | 2028-12-31 | 268.0 | True |
| 伊卡萨文化娱乐体育协会 | 2027-11-16 | 2028-12-31 | 347.0 | True |
| 瓜拉尼体育俱乐部（塞阿腊州） | 2027-11-16 | 2028-12-31 | 347.0 | True |
| 阿基道阿纳足球俱乐部 | 2027-11-16 | 2028-12-31 | 267.0 | True |
| 帕拉戈米纳斯足球俱乐部 | 2027-11-16 | 2028-12-31 | 363.0 | True |
| 雅可比纳 | 2027-11-16 | 2028-12-31 | 269.0 | True |
| 圣保罗水晶足球俱乐部 | 2027-11-16 | 2028-12-31 | 267.0 | True |
| 巴西阿鲁科体育 | 2027-11-16 | 2028-12-31 | 267.0 | True |

### Dani Granero（uid=2002098344）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 飓风体育协会 | 2026-11-22 | - | 0.0 | True |
| 特吉塞 | 2027-06-12 | - | 0.0 | True |
| 吉胡埃洛 | 2027-06-12 | 2028-06-30 | 370.0 | True |
| 拉奥利瓦体育俱乐部 | 2027-06-12 | - | 0.0 | True |
| 康斯坦西亚 | 2027-06-12 | 2028-06-30 | 402.0 | True |
| 穆蒂尔瓦人 | 2027-07-01 | 2028-06-30 | 309.0 | True |
| 埃赫阿体育协会 | 2027-07-01 | 2028-06-30 | 409.0 | True |
| 波夫拉人体育会 | 2027-07-01 | 2028-06-30 | 382.0 | True |
| 圣欧拉利娅佩尼亚体育俱乐部 | 2027-07-27 | 2028-06-30 | 378.0 | True |
| 伊维萨 | 2027-07-27 | 2028-06-30 | 367.0 | True |
| 赫雷斯 | 2027-07-27 | 2029-06-30 | 384.0 | True |
| 皇家阿维拉足球俱乐部 | 2027-07-27 | 2028-06-30 | 370.0 | True |

### Fodé Sylla（uid=2002105880）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 飓风体育协会 | 2027-05-06 | - | 0.0 | True |
| 孔波斯特拉 | 2027-07-01 | 2028-06-30 | 250.0 | True |
| 阿伦泰罗 | 2027-05-30 | 2029-06-30 | 274.0 | True |
| 塞斯陶 | 2027-07-01 | 2028-06-30 | 285.0 | True |
| 特鲁埃尔体育俱乐部 | 2027-07-01 | 2028-06-30 | 338.0 | True |
| 马尔韦利亚 | 2027-07-01 | 2028-06-30 | 224.0 | True |
| 欧罗巴体育俱乐部 | 2027-07-01 | 2028-06-30 | 282.0 | True |
| 托雷拉韦加体操 | 2027-07-01 | 2028-06-30 | 260.0 | True |
| 塞哥维亚人体操足球俱乐部 | 2027-07-01 | 2028-06-30 | 258.0 | True |
| 耶克拉人 | 2027-06-29 | 2028-06-30 | 292.0 | True |
| 科鲁克索 | 2027-07-01 | 2029-06-30 | 304.0 | True |
| 皇家西斯帕里斯 | 2027-07-31 | 2028-06-30 | 438.0 | True |

### Deivão（uid=2000248797）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 皮奥伊体育俱乐部 | 2027-08-16 | 2029-12-31 | 299.0 | True |
| 独立足球俱乐部 | 2027-07-26 | 2029-12-31 | 269.0 | True |
| 奥拉托里奥文娱俱乐部 | 2027-07-26 | 2027-12-31 | 269.0 | True |
| 马托格罗索普里马韦拉竞技俱乐部 | 2027-07-26 | 2029-12-31 | 269.0 | True |
| 埃斯博迪瓦社会 | 2027-07-24 | 2029-12-31 | 269.0 | True |
| 加尔韦斯竞技俱乐部 | 2027-08-03 | 2028-12-31 | 269.0 | True |
| 乌迈塔体育俱乐部 | 2027-08-03 | 2029-12-31 | 269.0 | True |
| 波尔图体育俱乐部 | 2027-08-03 | 2029-12-31 | 269.0 | True |
| 塞拉布兰卡体育俱乐部 | 2027-08-05 | 2028-12-31 | 269.0 | True |
| 教育项目管理机构足球俱乐部 | 2027-08-06 | 2028-12-31 | 269.0 | True |
| 圣雷蒙多体育俱乐部（罗赖马州） | 2027-08-12 | 2029-12-31 | 269.0 | True |

### Arne Maier（uid=91151072）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 圣埃蒂安足球俱乐部 | 2027-07-16 | 2031-06-30 | 31024.0 | True |
| 圣保利足球俱乐部 | 2027-07-07 | 2030-06-30 | 14835.0 | True |
| 勒阿弗尔足球俱乐部 | 2027-07-08 | 2031-06-30 | 11483.0 | True |
| 图卢兹足球俱乐部 | 2027-07-08 | 2030-06-30 | 12147.0 | True |
| 波鸿1848体育俱乐部 | 2027-07-08 | 2030-06-30 | 12768.0 | True |
| 蒙扎足球俱乐部 | 2027-07-08 | 2031-06-30 | 35260.0 | True |
| 桑普多利亚足球联盟俱乐部 | 2027-07-08 | 2030-06-30 | 12350.0 | True |
| 兰斯足球俱乐部 | 2027-07-08 | 2030-06-30 | 11462.0 | True |
| 马拉加 | 2027-07-08 | 2031-06-30 | 9356.0 | True |
| 萨索洛体育联盟足球俱乐部 | 2027-07-08 | 2030-06-30 | 22638.0 | True |

### Martín Tejón（uid=2000055622）

| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |
| --- | --- | --- | ---: | --- |
| 里尔奥林匹克体育俱乐部 | 2027-07-14 | 2032-06-30 | 26520.0 | True |
| 勒阿弗尔足球俱乐部 | 2027-06-30 | 2032-06-30 | 15160.0 | True |
| 萨索洛体育联盟足球俱乐部 | 2027-07-02 | 2030-06-30 | 22975.0 | True |
| 摩纳哥足球俱乐部 | 2027-07-04 | 2032-06-30 | 19688.0 | True |
| 兰斯足球俱乐部 | 2027-07-04 | 2030-06-30 | 11370.0 | True |
| 阿韦利诺1912体育联合会 | 2027-07-06 | 2032-06-30 | 21862.0 | True |
| 蒙扎足球俱乐部 | 2027-07-06 | 2031-06-30 | 26004.0 | True |
| 皇家马洛卡 | 2027-07-06 | 2031-06-30 | 18581.0 | True |
| 乔西亚里亚足球俱乐部 | 2027-07-06 | 2030-06-30 | 14650.0 | True |
| 柏林赫塔足球俱乐部 | 2027-07-06 | 2030-06-30 | 14633.0 | True |

</details>

## M. 与游戏内信息的交叉验证情况

| 检查项 | 结果 |
| --- | --- |
| 球员 UID 在球员表中存在 | 72,647 / 72,647 |
| 合同姓名与球员表姓名一致 | 72,614 / 72,647 |
| 当前俱乐部 UID 可解析 | 72,647 / 72,647 |
| 链记录俱乐部未解析 | 1 |
| 合同姓名与俱乐部表名称不一致 | 0 |
| 开始日期晚于结束日期 | 2 |
| 未来生效链记录 | 4,294 |
| 租借球员 | 868（缺日期 0） |
| 租借母俱乐部默认等于当前俱乐部 | 868 / 868 |
| 负工资记录 | 0 |
| 零工资记录 | 15,988 |

> **游戏界面交叉验证**：本轮没有自动操作 FM27 界面，也没有读取进程内存，因此“与游戏内可见信息逐项对照”标记为 **未完成（BLOCKED）**；上表只证明存档内部（球员表/俱乐部表/合同表）一致，不等同于游戏界面核对。

## N. fmsave 失败字段及具体原因

- **Build 覆盖不完整**：`known_build=false`，fmsave 未对该 FM27 Build 的全部 reader 注册专属布局。
- 本轮没有 reader 失败；但以下字段仍被 fmsave 标注为 **unconfirmed**，不能当作已验证事实：
  - `Contract.player_uid/player_name/club_uid/club_name/team_id/wage/start/end/kind/clauses/event_count/chain*`
  - `Contract.on_loan/loan_parent_club_uid/loan_start/loan_end`
- 合同缺结束日期：8,518
- 合同缺工资：42
- 合同缺类型：2,015
- 合同无条款：18,735

## O. 独立解析器进展

- fmsave 已成功读取真实存档的全部标准 reader，本轮**无需**启用独立合同链解析器。
- 已保留原始链记录（`raw_record_json`）与快照哈希，后续如需独立解析可逐条对照。
- 状态：`NOT_STARTED`（不存在阻塞，只是没有必要）。

## P. FMSuperScout 交叉验证情况

- 本轮没有可用的 FMSuperScout 导出/内存 dump，且未对运行中的 FM27 进程做内存读取。
- 合同链与内存当前状态的交叉验证：**BLOCKED**（缺少本地内存采集数据）。

## Q. OCR 备用路线进展

- 未启动 OCR：存档解析已成功，且自动操作游戏窗口需要用户明确授权。
- 状态：`NOT_STARTED`。

## R. 入库结果

- 数据库写入：`save_id=1`，快照 id=1
- 新增合同事件：**0**；重复跳过：88,021
- 合同事件与 `transfer_history` 分表存储；本轮没有写入任何转会记录。

## S. 尚未解决的问题

1. **当前存档身份未验证**：多个可加载存档共存，缺少进程内证据。
2. fmsave 对该 Build 的字段标记为 unconfirmed，仍需游戏界面或内存交叉验证。
3. 合同链中的同日多俱乐部记录不能判定为转会；历史转会金额/成交日期仍未知。
4. 游戏界面 OCR 与 FMSuperScout 内存对照未执行。

## T. 下一步自动执行计划

1. 在 FM27 内固定使用一个存档后，重新运行本脚本，身份状态应升级为 `unique_candidate`。
2. 接入 FMSuperScout 内存导出，对 100 名样本做 UID/俱乐部/工资/合同到期交叉验证。
3. 仅在获得授权后启用 OCR 采集转会历史页面，补齐金额与成交日期。
4. 用 SaveWatchService 持续监控存档，增量重读并比较合同链差异。
