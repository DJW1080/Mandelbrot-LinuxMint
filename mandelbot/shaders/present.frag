#version 400 core

uniform sampler2D uImage;
uniform vec2 uResolution;
uniform vec2 uScale;
uniform vec2 uOffset;
uniform sampler2D uOutgoing;
uniform vec2 uOldScale;
uniform vec2 uOldOffset;
uniform float uOpacity;
out vec4 fragmentColour;

void main() {
    // The camera follows the exact exponential path between completed detail frames.
    vec2 screen = gl_FragCoord.xy / uResolution;
    vec2 uv = (screen - 0.5) * uScale + 0.5 + uOffset;
    vec3 linearColour = texture(uImage, uv).rgb;
    if (uOpacity < 1.0)
        linearColour = mix(texture(uOutgoing, (screen - 0.5) * uOldScale + 0.5 + uOldOffset).rgb, linearColour, uOpacity);
    // sRGB textures filter in linear light, avoiding dark seams during movement.
    vec3 colour = mix(linearColour * 12.92,
        1.055 * pow(linearColour, vec3(1.0 / 2.4)) - 0.055,
        greaterThan(linearColour, vec3(0.0031308)));
    fragmentColour = vec4(colour, 1.0);
}
