uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform vec4 albedo_tint : source_color = vec4(1.0);
uniform float roughness = 0.88;
uniform bool has_normal = false;
uniform sampler2D normal_texture : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float normal_scale = 1.0;
uniform float wind_strength : hint_range(0.0, 2.0) = 0.7;
uniform float wind_speed : hint_range(0.0, 4.0) = 1.2;
uniform float plant_height = 1.0;
uniform float wind_phase = 0.0;
uniform float flutter = 0.0;
uniform float wind_time = -1.0;

void vertex() {
    float t = wind_time >= 0.0 ? wind_time : TIME;
    float phase = wind_phase + dot(NODE_POSITION_WORLD.xz, vec2(0.17, 0.11));
    float gust = sin(t * wind_speed * 0.9 + phase) + 0.35 * sin(t * wind_speed * 1.8 + phase * 0.7);
    float bend = plant_height * wind_strength * 0.035 * UV2.x * gust;
    VERTEX.x += bend;
    VERTEX.z += bend * 0.45;
    VERTEX.x += sin(t * wind_speed * 4.0 + UV2.y * 6.283185) * plant_height * wind_strength * 0.009 * flutter * (1.0-UV.y) * UV2.x;
}

void fragment() {
    vec4 color = texture(albedo_texture, UV) * albedo_tint;
    ALBEDO = color.rgb;
    ALPHA = color.a;
    ALPHA_SCISSOR_THRESHOLD = 0.45;
    ROUGHNESS = roughness;
    if (!FRONT_FACING) {
        NORMAL = -NORMAL;
    }
    if (has_normal) {
        NORMAL_MAP = texture(normal_texture, UV).rgb;
        NORMAL_MAP_DEPTH = normal_scale;
    }
}
