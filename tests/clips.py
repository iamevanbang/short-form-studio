"""Render Lab clips for tests, written here by hand: a card that turns and a number that counts."""
import json

COLORS = {"accent": "#ffcc33", "accent2": "#ff5577", "ink": "#ffffff", "paper": "#102a5c", "panel": "#222222"}
FONTS = {"title": "Poppins-Bold.ttf", "body": "Poppins-SemiBold.ttf"}
CODE = """export default function create({ THREE, scene, width, height, seconds, colors, text, rounded, plate, dot, step }) {
  const light = new THREE.DirectionalLight(0xffffff, 3); light.position.set(3, 6, 9); scene.add(light, new THREE.AmbientLight(0xffffff, .6));
  const card = new THREE.Mesh(rounded(6, 6, .8, .8), new THREE.MeshStandardMaterial({ color: colors.accent, roughness: .4 })), label = text('0', { size: 2, color: '#111111' });
  label.position.z = .45; card.add(label); scene.add(card);
  return t => { card.position.x = (t / seconds - .5) * 3; card.rotation.y = Math.sin(t * 2) * .5; label.setText(String(Math.round(100 * step(t, 0, seconds)))); };
}"""
PIC = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAB//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="


def clip(**more):
    return {"title": "Test card", "request": "a card with a number", "style": "", "seconds": 3, "clear": False, "sounds": [{"name": "ding", "at": 1.0, "gain": 0}],
            "code": CODE, "colors": COLORS, "fonts": FONTS, **more}


def js(**more):
    return json.dumps(clip(**more))
