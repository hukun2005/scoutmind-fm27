using ScoutMind.FMReader.Layouts;
using ScoutMind.FMReader.Probes;

namespace ScoutMind.FMReader.Tests;

/// <summary>身份字段判定：姓名槽或合同槽至少一个可读才算有效球员记录。</summary>
internal static class PlayerIdentityFieldTests
{
    private const ulong Person = 0x1200_0000;
    private const ulong Target = 0x1300_0000;

    public static void Run(TestHarness harness)
    {
        harness.Run("身份字段：姓名指针可读即有效", NamePointer);
        harness.Run("身份字段：合同指针可读即有效", ContractPointer);
        harness.Run("身份字段：全零不算有效", AllZero);
        harness.Run("身份字段：有内容但不可读不算有效", Unreadable);
        harness.Run("身份字段：未对齐指针不算有效", Misaligned);
    }

    private static LocatedObject PlayerObject() => new(Person, 0, 0, 0);

    private static void Prepare(FakeMemory memory, FM27_1_Layout layout)
    {
        memory.Write(Person, new byte[0x100]);
        memory.Write(Target, new byte[0x20]);
    }

    private static void NamePointer()
    {
        var memory = new FakeMemory();
        var layout = new FM27_1_Layout();
        Prepare(memory, layout);
        memory.WritePointer(Person + layout["PERO_COMMON_NAME"], Target);

        TestHarness.True(
            PlayerIdentityFields.HasReadableIdentityField(memory, PlayerObject(), layout),
            "姓名指针可读应判定为有效");
    }

    private static void ContractPointer()
    {
        var memory = new FakeMemory();
        var layout = new FM27_1_Layout();
        Prepare(memory, layout);
        memory.WritePointer(Person + layout["PERO_FULL_CONTRACT"], Target);

        TestHarness.True(
            PlayerIdentityFields.HasReadableIdentityField(memory, PlayerObject(), layout),
            "合同指针可读应判定为有效");
    }

    private static void AllZero()
    {
        var memory = new FakeMemory();
        var layout = new FM27_1_Layout();
        Prepare(memory, layout);

        TestHarness.True(!
            PlayerIdentityFields.HasReadableIdentityField(memory, PlayerObject(), layout),
            "全零应判定为无效");
    }

    private static void Unreadable()
    {
        var memory = new FakeMemory();
        var layout = new FM27_1_Layout();
        // 不写人物块：读取姓名槽会抛 MemoryUnreadableException。
        TestHarness.True(!
            PlayerIdentityFields.HasReadableIdentityField(memory, PlayerObject(), layout),
            "不可读应判定为无效");
    }

    private static void Misaligned()
    {
        var memory = new FakeMemory();
        var layout = new FM27_1_Layout();
        Prepare(memory, layout);
        memory.WritePointer(Person + layout["PERO_COMMON_NAME"], Target + 1);

        TestHarness.True(!
            PlayerIdentityFields.HasReadableIdentityField(memory, PlayerObject(), layout),
            "未对齐指针应判定为无效");
    }
}
