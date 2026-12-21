/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.world.item;

/** A stack as Fusion describes it: item, count, damage and the item's durability. */
public final class ItemStack {
    public static final ItemStack EMPTY = new ItemStack(Items.AIR, 0, 0, 0);
    private final Item item;
    private final int count, damage, maxDamage;

    public ItemStack(Item item, int count, int damage, int maxDamage) {
        this.item = item; this.count = count; this.damage = damage; this.maxDamage = maxDamage;
    }

    public Item getItem() { return item; }
    public int getCount() { return count; }
    public boolean isEmpty() { return count <= 0 || item == Items.AIR; }
    public int getDamageValue() { return damage; }
    public int getMaxDamage() { return maxDamage; }
    public boolean isDamageableItem() { return maxDamage > 0; }
    public boolean isDamaged() { return isDamageableItem() && damage > 0; }
    public boolean is(Item other) { return item == other; }
    @Override public String toString() { return count + " " + item; }
}
