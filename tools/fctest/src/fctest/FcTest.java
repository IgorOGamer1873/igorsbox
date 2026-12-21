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
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;

/** FC test mod. 0.1: a command, a recipe and a wand that sparks (server only).
 * 0.2: a gem, a glowing block and a pillar with an axis, registered on purpose out of alphabetical order. */
public class FcTest implements ModInitializer {
    static final String NS = "fctest";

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
        CommandRegistrationCallback.EVENT.register((dispatcher, ctx, selection) ->
            dispatcher.register(Commands.literal("fc").executes(c -> {
                c.getSource().sendSuccess(() -> Component.literal("§aFC funcionando! §7Servidor Fabric + cliente Fusion."), false);
                return 1;
            })));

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
