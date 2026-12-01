using ScoutMind.FMReader.Layouts;

namespace ScoutMind.FMReader.Probes;

/// <summary>
/// 人物记录的身份字段判定：姓名槽与合同槽是否至少有一个指向可读对象。
///
/// 这不是"猜测偏移"，而是用同一份布局做结构校验：同一个 dynamic-offset 会命中多个人物类，
/// 其中没有姓名也没有合同的候选不是有效球员记录。把判定集中在这里，定位器、诊断与测试共用一套规则。
/// </summary>
public static class PlayerIdentityFields
{
    /// <summary>参与判定的人物字段。</summary>
    public static readonly IReadOnlyList<string> Fields = new[]
    {
        "PERO_FIRST_NAME",
        "PERO_SECOND_NAME",
        "PERO_COMMON_NAME",
        "PERO_FULL_CONTRACT",
    };

    /// <summary>该记录是否至少有一个可读的身份字段。</summary>
    /// <param name="memory">只读内存。</param>
    /// <param name="player">人物对象。</param>
    /// <param name="layout">布局。</param>
    /// <returns>至少一个字段指向可读对象时为 <c>true</c>。</returns>
    public static bool HasReadableIdentityField(IMemorySource memory, LocatedObject player, ILayout layout)
    {
        ArgumentNullException.ThrowIfNull(memory);
        ArgumentNullException.ThrowIfNull(layout);
        foreach (var key in Fields)
        {
            if (!layout.Offsets.ContainsKey(key))
            {
                continue;
            }

            try
            {
                if (IsPlausiblePointer(memory, memory.Pointer(player.Person + layout[key])))
                {
                    return true;
                }
            }
            catch (MemoryUnreadableException)
            {
                return false;
            }
        }

        return false;
    }

    /// <summary>堆指针合理性：非空、8 字节对齐、用户态地址范围、且 8 字节可读。</summary>
    /// <param name="memory">只读内存。</param>
    /// <param name="address">地址。</param>
    /// <returns>合理时为 <c>true</c>。</returns>
    public static bool IsPlausiblePointer(IMemorySource memory, ulong address)
    {
        if (address < 0x10000 || address > 0x7FFF_FFFF_FF00 || (address & 0x7) != 0)
        {
            return false;
        }

        try
        {
            return memory.IsReadable(address, 8);
        }
        catch (MemoryUnreadableException)
        {
            return false;
        }
    }
}
