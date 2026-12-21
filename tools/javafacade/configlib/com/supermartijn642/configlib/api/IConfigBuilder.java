package com.supermartijn642.configlib.api;

import java.util.function.Supplier;

public interface IConfigBuilder {
    IConfigBuilder push(String category);
    IConfigBuilder pop();
    IConfigBuilder categoryComment(String comment);
    IConfigBuilder gameRestart();
    IConfigBuilder dontSync();
    IConfigBuilder onlyOnClient();
    IConfigBuilder onlyOnServer();
    IConfigBuilder comment(String comment);
    Supplier<Boolean> define(String name, boolean def);
    Supplier<Integer> define(String name, int def, int min, int max);
    Supplier<Long> define(String name, long def, long min, long max);
    Supplier<Double> define(String name, double def, double min, double max);
    <T extends Enum<T>> Supplier<T> define(String name, T def);
    Supplier<String> define(String name, String def, int minLength, int maxLength);
    void build();
}
