package fctest;

import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.player.UseItemCallback;
import net.fabricmc.fabric.api.networking.v1.ServerPlayConnectionEvents;
import net.minecraft.commands.Commands;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionResult;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.RedstoneLampBlock;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.core.particles.SimpleParticleType;
import net.fabricmc.fabric.api.particle.v1.FabricParticleTypes;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;

/** FC test mod. 0.1: a command, a recipe and a wand that sparks (server only).
 * 0.2: a gem, a glowing block and a pillar with an axis, registered on purpose out of alphabetical order.
 * 0.3: a lamp that gives light 9 only when lit (per-state light), a sound and a particle of its own (/fcfx).
 * 0.4: a menu of its own (/fcmenu): five slots in a cross, a result slot and a data slot, then the player's. */
public class FcTest implements ModInitializer {
    static final String NS = "fctest";

    static net.minecraft.world.inventory.MenuType<BoxMenu> BOX;
    static final net.minecraft.world.SimpleContainer BOX_ITEMS = new net.minecraft.world.SimpleContainer(6);

    /** A result slot: players only take from it (the name ends like vanilla's result slots). */
    static class FcResultSlot extends net.minecraft.world.inventory.Slot {
        FcResultSlot(net.minecraft.world.Container c, int i, int x, int y) { super(c, i, x, y, net.minecraft.world.inventory.Slot.Section.RESULT); }
        @Override public boolean mayPlace(ItemStack stack) { return false; }
    }

    public static class BoxMenu extends net.minecraft.world.inventory.AbstractContainerMenu {
        public BoxMenu(int id, net.minecraft.world.entity.player.Inventory inv) { this(id, inv, new net.minecraft.world.SimpleContainer(6)); }
        BoxMenu(int id, net.minecraft.world.entity.player.Inventory inv, net.minecraft.world.Container c) {
            super(BOX, id);
            int[][] cross = {{44, 20}, {26, 38}, {44, 38}, {62, 38}, {44, 56}};
            for (int i = 0; i < 5; i++) addSlot(new net.minecraft.world.inventory.Slot(c, i, cross[i][0], cross[i][1], net.minecraft.world.inventory.Slot.Section.CONTAINER));
            addSlot(new FcResultSlot(c, 5, 116, 38));
            addStandardInventorySlots(inv, 8, 84);
            var data = new net.minecraft.world.inventory.SimpleContainerData(1);
            data.set(0, 7);
            addDataSlots(data);
        }
        @Override public ItemStack quickMoveStack(net.minecraft.world.entity.player.Player p, int i) { return ItemStack.EMPTY; }
        @Override public boolean stillValid(net.minecraft.world.entity.player.Player p) { return true; }
    }

    /** MenuType's constructor and its MenuSupplier are private (mods widen them with Fabric's access widener). */
    @SuppressWarnings("unchecked")
    static net.minecraft.world.inventory.MenuType<BoxMenu> boxType() {
        try {
            Class<?> supplierType = Class.forName("net.minecraft.world.inventory.MenuType$MenuSupplier");
            Object supplier = java.lang.reflect.Proxy.newProxyInstance(supplierType.getClassLoader(), new Class<?>[] {supplierType},
                (proxy, method, args) -> switch (method.getName()) {
                    case "create" -> new BoxMenu((Integer) args[0], (net.minecraft.world.entity.player.Inventory) args[1]);
                    case "hashCode" -> System.identityHashCode(proxy);
                    case "equals" -> proxy == args[0];
                    default -> "FcTest.BoxMenu::new";
                });
            var make = net.minecraft.world.inventory.MenuType.class.getDeclaredConstructor(supplierType, net.minecraft.world.flag.FeatureFlagSet.class);
            make.setAccessible(true);
            return (net.minecraft.world.inventory.MenuType<BoxMenu>) make.newInstance(supplier, net.minecraft.world.flag.FeatureFlags.VANILLA_SET);
        } catch (ReflectiveOperationException e) {
            throw new RuntimeException(e);
        }
    }

    static ResourceKey<Item> itemKey(String path) {
        return ResourceKey.create(Registries.ITEM, Identifier.fromNamespaceAndPath(NS, path));
    }

    static Block block(String path, java.util.function.Function<BlockBehaviour.Properties, Block> make, BlockBehaviour.Properties props) {
        ResourceKey<Block> key = ResourceKey.create(Registries.BLOCK, Identifier.fromNamespaceAndPath(NS, path));
        Block b = Registry.register(BuiltInRegistries.BLOCK, key, make.apply(props.setId(key)));
        Registry.register(BuiltInRegistries.ITEM, itemKey(path), new BlockItem(b, new Item.Properties().setId(itemKey(path)).useBlockDescriptionPrefix()));
        return b;
    }

    @Override
    public void onInitialize() {
        // the order is not alphabetical on purpose: Fusion numbers them alphabetically, FC Bridge reorders the server
        Registry.register(BuiltInRegistries.ITEM, itemKey("fc_gem"), new Item(new Item.Properties().setId(itemKey("fc_gem")).rarity(Rarity.UNCOMMON)));
        block("zz_glow_block", Block::new, BlockBehaviour.Properties.of().strength(1.5f, 6f).lightLevel(s -> 12)
            .sound(BlockSoundSets.AMETHYST_BLOCK).mapColor(MapColor.COLOR_PURPLE).requiresCorrectToolForDrops());
        block("aa_pillar", RotatedPillarBlock::new, BlockBehaviour.Properties.of().strength(2f, 6f).mapColor(MapColor.COLOR_PURPLE)
            .requiresCorrectToolForDrops());
        // 0.2.1: animated textures (assets only: a tall PNG of frames and a .mcmeta)
        block("anim_block", Block::new, BlockBehaviour.Properties.of().strength(1f, 3f).lightLevel(s -> 8)
            .sound(BlockSoundSets.AMETHYST_BLOCK).mapColor(MapColor.COLOR_PURPLE));
        Registry.register(BuiltInRegistries.ITEM, itemKey("anim_item"), new Item(new Item.Properties().setId(itemKey("anim_item")).rarity(Rarity.RARE)));
        // 0.3: light 9 when lit (the vanilla redstone lamp gives 15), so the light Fusion shows comes from the mod's own number
        block("fc_lamp", RedstoneLampBlock::new, BlockBehaviour.Properties.of().strength(0.3f)
            .lightLevel(s -> s.getValue(RedstoneLampBlock.LIT) ? 9 : 0).sound(BlockSoundSets.GLASS).mapColor(MapColor.COLOR_PURPLE));
        Identifier pingId = Identifier.fromNamespaceAndPath(NS, "ping");
        SoundEvent ping = Registry.register(BuiltInRegistries.SOUND_EVENT, pingId, SoundEvent.createVariableRangeEvent(pingId));
        SimpleParticleType spark = Registry.register(BuiltInRegistries.PARTICLE_TYPE, Identifier.fromNamespaceAndPath(NS, "spark"), FabricParticleTypes.simple());
        BOX = Registry.register(BuiltInRegistries.MENU, Identifier.fromNamespaceAndPath(NS, "fc_box"), boxType());
        CommandRegistrationCallback.EVENT.register((dispatcher, ctx, selection) -> {
            dispatcher.register(Commands.literal("fcmenu").executes(c -> {
                c.getSource().getPlayerOrException().openMenu(new net.minecraft.world.SimpleMenuProvider(
                    (id, inv, pl) -> new BoxMenu(id, inv, BOX_ITEMS), Component.literal("FC Box")));
                return 1;
            }));
            dispatcher.register(Commands.literal("fc").executes(c -> {
                c.getSource().sendSuccess(() -> Component.literal("§aFC funcionando! §7Servidor Fabric + cliente Fusion."), false);
                return 1;
            }));
            // the mod's own sound at the player and its own particle in front of them
            dispatcher.register(Commands.literal("fcfx").executes(c -> {
                var src = c.getSource();
                var player = src.getPlayerOrException();
                var look = player.getLookAngle();
                double x = player.getX() + look.x * 2, y = player.getEyeY() + look.y * 2, z = player.getZ() + look.z * 2;
                src.getLevel().sendParticles(spark, x, y, z, 40, 0.4, 0.4, 0.4, 0.0);
                src.getLevel().playSound(null, player.getX(), player.getY(), player.getZ(), ping, SoundSource.PLAYERS, 1.0f, 1.0f);
                src.sendSuccess(() -> Component.literal("fcfx"), false);
                return 1;
            }));
        });

        ServerPlayConnectionEvents.JOIN.register((handler, sender, server) ->
            handler.getPlayer().sendSystemMessage(Component.literal("§6[FC] §fMod de teste carregado. Digite §e/fc§f.")));

        UseItemCallback.EVENT.register((player, level, hand) -> {
            ItemStack stack = player.getItemInHand(hand);
            if (!stack.is(Items.STICK) || !Boolean.TRUE.equals(stack.get(DataComponents.ENCHANTMENT_GLINT_OVERRIDE))) {
                return InteractionResult.PASS;
            }
            if (level instanceof ServerLevel server && !player.getCooldowns().isOnCooldown(stack)) {
                var look = player.getLookAngle();
                double x = player.getX() + look.x * 1.5, y = player.getEyeY() + look.y * 1.5, z = player.getZ() + look.z * 1.5;
                server.sendParticles(ParticleTypes.ELECTRIC_SPARK, x, y, z, 30, 0.3, 0.3, 0.3, 0.2);
                server.sendParticles(ParticleTypes.FIREWORK, x, y, z, 15, 0.2, 0.2, 0.2, 0.05);
                level.playSound(null, x, y, z, SoundEvents.AMETHYST_BLOCK_CHIME, SoundSource.PLAYERS, 1.0f, 1.5f);
                player.getCooldowns().addCooldown(stack, 10);
            }
            return InteractionResult.SUCCESS;
        });
    }
}
