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
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/** FC test mod: only the server needs it. A command, a recipe (in data/) and a wand that sparks. */
public class FcTest implements ModInitializer {
    @Override
    public void onInitialize() {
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
