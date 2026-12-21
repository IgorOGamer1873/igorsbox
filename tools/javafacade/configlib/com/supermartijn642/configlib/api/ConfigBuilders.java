/* Fusion facade of SuperMartijn642's Config Lib: its names, our own code. Each setting keeps its default for now. */
package com.supermartijn642.configlib.api;

public interface ConfigBuilders {
    static IConfigBuilder newJsonConfig(String modid, String name, boolean hasGeneralSection) { return new Defaults(); }
    static IConfigBuilder newTomlConfig(String modid, String name, boolean hasGeneralSection) { return new Defaults(); }
}
