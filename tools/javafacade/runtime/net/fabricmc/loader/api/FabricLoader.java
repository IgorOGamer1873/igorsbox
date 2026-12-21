/* Fusion: Fabric Loader's names, our own code; the mods present are put in when the mod is translated. */
package net.fabricmc.loader.api;

public interface FabricLoader {
    static FabricLoader getInstance() { return net.minecraft.fusion.Loader.INSTANCE; }
    boolean isModLoaded(String id);
    boolean isDevelopmentEnvironment();
    java.nio.file.Path getConfigDir();
    java.nio.file.Path getGameDir();
}
