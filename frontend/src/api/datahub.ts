/**
 * §V3.3.0 数据中心 endpoints（自动识别 / 自动修复 / 一键导入）。
 *
 * 与数据引擎工作流共享契约，界面不假设旧接口行为。
 */

import type {
  AutoScanStatus,
  BuildCompatibilityDetail,
  BuildValidationJob,
  DataHubCapabilities,
  DataHubImportReport,
  DataHubStatus,
  LiveScanJob,
  SaveFileEntry,
} from '../types/datahub'
import { apiGet, http } from './client'
/**
 * `GET /data-hub/status` — 游戏连接、存档、记录数、健康与待确认数量。
 * @returns 数据中心状态面板所需的全部真实数据。
 */
export function getDataHubStatus(): Promise<DataHubStatus> {
  return apiGet<DataHubStatus>('/data-hub/status')
}

/**
 * `GET /data-hub/compatibility/build` — 当前构建的兼容性细分状态。
 * @param buildId 可显式指定构建号；默认由后端从 Steam 清单读取。
 */
export function getBuildCompatibility(buildId?: string): Promise<BuildCompatibilityDetail> {
  return apiGet<BuildCompatibilityDetail>(
    '/data-hub/compatibility/build',
    buildId ? { build_id: buildId } : undefined,
  )
}

/**
 * `POST /data-hub/compatibility/validate` — 启动本机读取器的真实验证。
 */
export async function startBuildValidation(buildId?: string): Promise<BuildValidationJob> {
  const response = await http.post<BuildValidationJob>('/data-hub/compatibility/validate', null, {
    params: buildId ? { build_id: buildId } : undefined,
  })
  return response.data
}

/**
 * `GET /data-hub/compatibility/validate` — 验证进度。
 */
export function getBuildValidationStatus(buildId?: string): Promise<BuildValidationJob> {
  return apiGet<BuildValidationJob>(
    '/data-hub/compatibility/validate',
    buildId ? { build_id: buildId } : undefined,
  )
}

/**
 * `GET /data-hub/capabilities` — 引擎支持的来源、格式与修复级别。
 */
export function getDataHubCapabilities(): Promise<DataHubCapabilities> {
  return apiGet<DataHubCapabilities>('/data-hub/capabilities')
}

/**
 * `POST /data-hub/live-scan` — 一键扫描：后台运行本机读取器，完成后自动导入当前存档。
 * @param saveFile 用户确认的当前存档文件；提供时先登记并人工确认存档身份。
 * @returns 刚启动（或已在运行）的任务状态。
 */
export async function startLiveScan(saveFile?: string): Promise<LiveScanJob> {
  const response = await http.post<LiveScanJob>('/data-hub/live-scan', null, {
    params: saveFile ? { save_file: saveFile } : undefined,
  })
  return response.data
}

/**
 * `GET /data-hub/save-files` — 列出 FM27 存档文件（按修改时间倒序），用于确认当前存档。
 */
export function getSaveFiles(): Promise<{ items: SaveFileEntry[] }> {
  return apiGet<{ items: SaveFileEntry[] }>('/data-hub/save-files')
}

/**
 * `GET /data-hub/live-scan` — 一键扫描进度，前端每 2 秒轮询一次。
 */
export function getLiveScanStatus(): Promise<LiveScanJob> {
  return apiGet<LiveScanJob>('/data-hub/live-scan')
}

/**
 * `GET /data-hub/auto-scan` — 自动扫描监督器状态。
 *
 * 游戏重启或存档载入后由后端自动触发，不需要用户在页面上点「同步游戏数据」。
 */
export function getAutoScanStatus(): Promise<AutoScanStatus> {
  return apiGet<AutoScanStatus>('/data-hub/auto-scan')
}

/**
 * `POST /data-hub/import` — 一键导入（识别、校验、修复、去重、验证）。
 * @param file 用户选择的扫描文件。
 * @param options `dry_run` 只做预检不写库；`save_id` 指定目标存档。
 * @returns 导入报告；`BLOCKED` 由调用方按失败展示。
 */
export async function importDataFile(
  file: File,
  options: { dryRun?: boolean; operationId?: string; saveId?: number | null; save_id?: number | null } = {},
): Promise<DataHubImportReport> {
  const form = new FormData()
  form.append('file', file, file.name)
  const response = await http.post<DataHubImportReport>('/data-hub/import', form, {
    // 大文件导入需要更长的等待时间；服务端仍有并发与体积限制。
    timeout: 180000,
    params: {
      dry_run: options.dryRun === true ? true : undefined,
      filename: file.name,
      operation_id: options.operationId,
      save_id: options.save_id ?? options.saveId ?? undefined,
    },
  })
  return response.data
}
