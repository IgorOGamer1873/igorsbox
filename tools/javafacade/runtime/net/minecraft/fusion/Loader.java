package net.minecraft.fusion;

import java.util.Set;
import net.fabricmc.loader.api.FabricLoader;

public final class Loader implements FabricLoader {
    public static final Loader INSTANCE = new Loader();
    public static Set<String> mods = Set.of();
    @Override public boolean isModLoaded(String id) { return mods.contains(id); }
    @Override public boolean isDevelopmentEnvironment() { return false; }
    @Override public java.nio.file.Path getConfigDir() { return java.nio.file.Path.of("config"); }
    @Override public java.nio.file.Path getGameDir() { return java.nio.file.Path.of("."); }
}
