using FMSuperScout;
using ScoutMind.FMReader.Probes;

namespace ScoutMind.FMReader.Engine;

/// <summary>
/// 对上游只读内存访问的包装：所有读取都经过 <c>ReadProcessMemory</c>，不写入、不注入。
/// </summary>
public sealed class WinMemorySource : IMemorySource, IDisposable
{
    private readonly GameProcess _game;
    private readonly MemScan _scan;

    private WinMemorySource(GameProcess game, MemScan scan)
    {
        _game = game;
        _scan = scan;
    }

    /// <summary>打开当前定位到的 fm.exe。</summary>
    /// <returns>内存源。</returns>
    /// <exception cref="Probes.MemoryUnreadableException">无法打开进程。</exception>
    public static WinMemorySource Open()
    {
        var location = new FmProcessLocator().Locate();
        if (location.ProcessId is null)
        {
            throw new MemoryUnreadableException(0);
        }

        System.Diagnostics.Process process;
        try
        {
            process = System.Diagnostics.Process.GetProcessById(location.ProcessId.Value);
        }
        catch (ArgumentException)
        {
            throw new MemoryUnreadableException(0);
        }

        GameProcess game;
        try
        {
            game = GameProcess.Open(process);
        }
        catch (System.ComponentModel.Win32Exception)
        {
            throw new MemoryUnreadableException(0);
        }

        return new WinMemorySource(game, new MemScan(game));
    }

    /// <summary>底层扫描对象（定位器复用）。</summary>
    internal MemScan Scan => _scan;

    /// <summary>底层游戏进程（定位器复用）。</summary>
    internal GameProcess Game => _game;

    /// <inheritdoc />
    public IReadOnlyList<MemoryRegion> Regions =>
        _scan.ScanRegions.Select(static item => new MemoryRegion(item.start, item.size)).ToArray();

    /// <summary>上游扫描器解析出的模块边界（0 表示未解析）。</summary>
    public ModuleBounds Bounds => new(
        GpBase: _scan.GpBase,
        GpEnd: _scan.GpEnd,
        GaBase: _scan.GaBase,
        GaEnd: _scan.GaEnd,
        ScanRegionCount: _scan.ScanRegions.Count,
        PluginPath: _scan.GpPath);

    /// <inheritdoc />
    public bool TryReadBlock(ulong address, byte[] buffer, int length) =>
        length > 0 && length <= buffer.Length && _scan.ReadBlock(address, buffer, length);

    /// <inheritdoc />
    public bool InModule(ulong address) => _scan.InGp(address) || _scan.InGa(address);

    /// <inheritdoc />
    public bool IsReadable(ulong address, int length)
    {
        if (address == 0 || length <= 0)
        {
            return false;
        }

        var buffer = new byte[length];
        return _scan.ReadBlock(address, buffer, length);
    }

    /// <inheritdoc />
    public byte Byte(ulong address)
    {
        var buffer = new byte[1];
        return _scan.ReadBlock(address, buffer, 1) ? buffer[0] : throw new MemoryUnreadableException(address);
    }

    /// <inheritdoc />
    public ushort UInt16(ulong address)
    {
        var buffer = new byte[2];
        return _scan.ReadBlock(address, buffer, 2)
            ? BitConverter.ToUInt16(buffer, 0)
            : throw new MemoryUnreadableException(address);
    }

    /// <inheritdoc />
    public uint UInt32(ulong address)
    {
        var buffer = new byte[4];
        return _scan.ReadBlock(address, buffer, 4)
            ? BitConverter.ToUInt32(buffer, 0)
            : throw new MemoryUnreadableException(address);
    }

    /// <inheritdoc />
    public ulong Pointer(ulong address)
    {
        var buffer = new byte[8];
        return _scan.ReadBlock(address, buffer, 8)
            ? BitConverter.ToUInt64(buffer, 0)
            : throw new MemoryUnreadableException(address);
    }

    /// <inheritdoc />
    public string? NestedString(ulong address) => _scan.NestedString(address);

    /// <inheritdoc />
    public string? IndirectString(ulong address) => _scan.IndirectString(address);

    /// <inheritdoc />
    public void Dispose()
    {
        _scan.ReleaseSnapshot();
        _game.Dispose();
    }
}

/// <summary>打开只读内存的工厂；测试用假实现代替真实进程。</summary>
public interface IProbeEnvironment
{
    /// <summary>打开内存源。</summary>
    /// <returns>内存源。</returns>
    IMemorySource Open();

    /// <summary>创建对象定位器。</summary>
    /// <param name="memory">内存源。</param>
    /// <returns>定位器。</returns>
    IObjectLocator CreateLocator(IMemorySource memory);
}

/// <summary>默认环境：真实 fm.exe 进程 + 堆扫描。</summary>
public sealed class WinMemoryEnvironment : IProbeEnvironment
{
    /// <inheritdoc />
    public IMemorySource Open() => WinMemorySource.Open();

    /// <inheritdoc />
    public IObjectLocator CreateLocator(IMemorySource memory) => new HeapObjectLocator((WinMemorySource)memory);
}

/// <summary>定位结果：通过身份字段校验的球员样本，以及候选/跳过计数。</summary>
/// <param name="Players">样本。</param>
/// <param name="Candidates">扫描到的同类候选总数。</param>
/// <param name="Skipped">因没有任何身份字段而被跳过的候选数。</param>
public sealed record PlayerLocateSample(IReadOnlyList<LocatedObject> Players, int Candidates, int Skipped);

/// <summary>可做身份字段校验的定位器（真实扫描器实现；测试替身可以不实现）。</summary>
public interface IValidatedPlayerLocator
{
    /// <summary>只返回带身份字段的球员记录。</summary>
    /// <param name="layout">布局。</param>
    /// <param name="max">最多返回数量。</param>
    /// <param name="budget">时间预算。</param>
    /// <returns>样本与计数。</returns>
    PlayerLocateSample FindPlayersValidated(ScoutMind.FMReader.Layouts.ILayout layout, int max, TimeSpan budget);
}

/// <summary>
/// 有界对象定位：按上游的分类器在堆里找对象，只收集少量样本，并且有时间预算。
///
/// 这里只做"定位 + 分类"，不做字段解读——字段正确性由 <see cref="ObjectProbes"/> 判断。
/// </summary>
public sealed class HeapObjectLocator : IObjectLocator, IValidatedPlayerLocator
{
    private readonly WinMemorySource _memory;

    /// <summary>创建定位器。</summary>
    /// <param name="memory">内存源。</param>
    public HeapObjectLocator(WinMemorySource memory)
    {
        _memory = memory ?? throw new ArgumentNullException(nameof(memory));
    }

    /// <inheritdoc />
    public IReadOnlyList<LocatedObject> FindPlayers(ScoutMind.FMReader.Layouts.ILayout layout, int max, TimeSpan budget) =>
        ScanFor(ObjKind.Player, max, budget);

    /// <summary>
    /// 跨内存区域取样：每个区域最多取 <paramref name="perRegion"/> 个对象，避免"地址最靠前的
    /// 一个分配区"垄断样本。匿名/未加载记录集中在低地址区，固定取前 N 个会产生采样偏差。
    /// </summary>
    /// <param name="layout">布局。</param>
    /// <param name="perRegion">每个区域最多取样数。</param>
    /// <param name="maxTotal">总上限（防止区域很多时无限增长）。</param>
    /// <param name="budget">时间预算。</param>
    /// <returns>多样化样本。</returns>
    public IReadOnlyList<LocatedObject> FindPlayersDiverse(ScoutMind.FMReader.Layouts.ILayout layout, int perRegion, int maxTotal, TimeSpan budget) =>
        ScanFor(ObjKind.Player, Math.Max(1, maxTotal), budget, Math.Max(1, perRegion));

    /// <summary>
    /// 只收集"带身份字段"的球员记录：姓名槽或合同槽至少一个指向可读对象。
    ///
    /// 同一个 dynamic-offset（0x288）会命中多个人物类；地址最靠前的一批记录没有姓名也没有合同，
    /// 固定取前 N 个会让姓名/合同探测恒为 0。这里按结构字段做接受判定，并统计被跳过的候选，
    /// 让"采样偏差"变成可解释的诊断数字，而不是静默过滤。
    /// </summary>
    /// <param name="layout">布局。</param>
    /// <param name="max">最多返回数量。</param>
    /// <param name="budget">时间预算。</param>
    /// <returns>样本与被跳过的候选数量。</returns>
    public PlayerLocateSample FindPlayersValidated(ScoutMind.FMReader.Layouts.ILayout layout, int max, TimeSpan budget)
    {
        ArgumentNullException.ThrowIfNull(layout);
        var candidates = 0;
        var skipped = 0;
        var players = ScanFor(
            ObjKind.Player,
            max,
            budget,
            accept: player =>
            {
                candidates++;
                if (HasIdentityField(player, layout))
                {
                    return true;
                }

                skipped++;
                return false;
            });
        return new PlayerLocateSample(players, candidates, skipped);
    }

    private bool HasIdentityField(LocatedObject player, ScoutMind.FMReader.Layouts.ILayout layout) =>
        ScoutMind.FMReader.Probes.PlayerIdentityFields.HasReadableIdentityField(_memory, player, layout);

    /// <inheritdoc />
    public IReadOnlyList<LocatedObject> FindClubs(ScoutMind.FMReader.Layouts.ILayout layout, int max, TimeSpan budget) =>
        ScanFor(ObjKind.Club, max, budget);

    private List<LocatedObject> ScanFor(
        ObjKind kind,
        int max,
        TimeSpan budget,
        int perRegionLimit = 0,
        Func<LocatedObject, bool>? accept = null)
    {
        var found = new List<LocatedObject>(max);
        var scan = _memory.Scan;
        var deadline = DateTime.UtcNow + budget;
        var buffer = new byte[1 << 20];
        var fields = Fields.FM27; // 仅用于 vtable → 类别分类（结构判断），字段偏移来自 ScoutMind 布局。

        foreach (var (start, size) in scan.ScanRegions)
        {
            if (size < 0x40)
            {
                continue;
            }

            ulong scanned = 0;
            var regionHits = 0;
            while (scanned < size)
            {
                if (DateTime.UtcNow > deadline || found.Count >= max)
                {
                    return found;
                }

                if (perRegionLimit > 0 && regionHits >= perRegionLimit)
                {
                    break;
                }

                var want = (int)Math.Min((ulong)buffer.Length, size - scanned);
                var chunkBase = start + scanned;
                if (!scan.ReadBlock(chunkBase, buffer, want))
                {
                    scanned += (ulong)Math.Min(1 << 20, want);
                    continue;
                }

                for (var offset = 0; offset + 0x10 <= want; offset += 8)
                {
                    var vtable = BitConverter.ToUInt64(buffer, offset);
                    if (!scan.InGp(vtable) && !scan.InGa(vtable))
                    {
                        continue;
                    }

                    var address = chunkBase + (ulong)offset;
                    var cls = scan.Classify(vtable, address, fields);
                    if (cls is null || cls.Kind != kind)
                    {
                        continue;
                    }

                    var located = new LocatedObject(address, cls.BlockOff, cls.PersonOff, cls.DbOff);
                    if (accept is not null && !accept(located))
                    {
                        offset += 0x10;
                        continue;
                    }

                    found.Add(located);
                    regionHits++;
                    if (found.Count >= max)
                    {
                        return found;
                    }

                    offset += 0x10; // 同一对象内部不可能再次命中 vtable，跳过紧邻位置
                }

                scanned += (ulong)want;
            }
        }

        return found;
    }
}
