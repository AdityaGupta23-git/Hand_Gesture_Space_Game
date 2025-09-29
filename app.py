import streamlit as st
import cv2
import mediapipe as mp
import numpy as np
import random
import time
import pygame

st.set_page_config(page_title="Galactic Space Battle – Arcade", layout="wide")
st.title("🚀 Galactic Space Battle – Arcade Edition")

# --- Initialize pygame ---
pygame.mixer.init()
pygame.mixer.music.load("bg_music.wav")
pygame.mixer.music.play(-1)

# --- Sounds ---
def make_sound(freq):
    sr = 44100; t = np.linspace(0, 0.1, int(sr*0.1), False)
    wave = np.sin(2*np.pi*freq*t)*0.5
    audio = np.int16(wave*32767)
    return pygame.sndarray.make_sound(np.column_stack([audio,audio]))

laser_sound = make_sound(600)
explosion_sound = make_sound(200)
powerup_sound = make_sound(400)
boss_hit_sound = make_sound(150)

# --- Load sprites ---
def load_sprite(path, size=None):
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if size: img = cv2.resize(img, size)
    return img

player_sprite = load_sprite("player.png",(50,50))
enemy_sprite = load_sprite("enemy.png",(50,50))
tank_enemy_sprite = load_sprite("boss.png",(80,80))
boss_sprite = load_sprite("boss.png",(120,120))
laser_sprite = load_sprite("laser.png",(5,20))
bomb_sprite = load_sprite("bomb.png",(15,15))
powerup_sprites = {
    "shield": load_sprite("powerup_shield.png",(25,25)),
    "double_laser": load_sprite("powerup_double.png",(25,25)),
    "health": load_sprite("powerup_health.png",(25,25))
}

# --- MediaPipe Hands ---
mp_hands = mp.solutions.hands
hands = mp_hands.Hands(max_num_hands=1, min_detection_confidence=0.7)
FRAME_WINDOW = st.image([])

# --- Game variables ---
WIDTH, HEIGHT = 640, 480
player_pos = [WIDTH//2, HEIGHT-70]
player_health = 5
score = 0
start_time = time.time()
boss_timer = 0
last_powerup_spawn = 0

enemies = []
bosses = []
bombs = []
lasers = []
powerups = []
particles = []

last_laser_time = 0
HIT_DELAY = 0.3
shield_active = False
double_laser = False
shield_timer = 0
double_laser_timer = 0

# --- Video capture ---
cap = cv2.VideoCapture(0)

# --- Helper functions ---
def get_hand_position(frame):
    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    result = hands.process(frame_rgb)
    h, w, _ = frame.shape
    if result.multi_hand_landmarks:
        hand = result.multi_hand_landmarks[0]
        cx = int(hand.landmark[mp_hands.HandLandmark.WRIST].x * w)
        cy = int(hand.landmark[mp_hands.HandLandmark.WRIST].y * h)
        fingertip = hand.landmark[mp_hands.HandLandmark.INDEX_FINGER_TIP].y
        mcp = hand.landmark[mp_hands.HandLandmark.INDEX_FINGER_MCP].y
        open_palm = fingertip < mcp
        return cx, cy, open_palm
    return None, None, False

def spawn_enemy(enemy_type="basic"):
    x = random.randint(0, WIDTH-50)
    if enemy_type=="basic":
        return {"pos":[x,-50], "type":"basic", "health":1, "bomb_timer":time.time(), "direction":1, "bomb_count":0}
    elif enemy_type=="fast":
        return {"pos":[x,-50], "type":"fast", "health":1, "bomb_timer":time.time(), "direction":1, "bomb_count":0}
    elif enemy_type=="tank":
        return {"pos":[x,-80], "type":"tank", "health":3, "bomb_timer":time.time(), "direction":1, "bomb_count":0}

def spawn_boss():
    return {"pos":[random.randint(0,WIDTH-120),-120], "health":15, "bomb_timer":time.time(), 
            "pattern_timer":time.time(), "bomb_count":0, "laser_sweep_timer":time.time()}

def spawn_powerup(pos=None):
    kind = random.choice(["shield","double_laser","health"])
    if pos is None:
        pos = [random.randint(50, WIDTH-50), -25]
    return {"pos": pos, "kind": kind}

def overlay_image(bg, fg, x, y):
    h, w = fg.shape[:2]
    if y+h > HEIGHT or x+w>WIDTH or x<0 or y<0:
        return bg
    alpha = fg[:,:,3]/255.0
    for c in range(3):
        bg[y:y+h, x:x+w, c] = fg[:,:,c]*alpha + bg[y:y+h, x:x+w, c]*(1-alpha)
    return bg

def add_particles(x, y, color=(255,255,0)):
    for _ in range(5):
        particles.append({"pos":[x,y], "vel":[random.uniform(-2,2), random.uniform(-2,2)], "color":color, "timer":time.time()})

# --- Starfield ---
stars = [[random.randint(0,WIDTH), random.randint(0,HEIGHT)] for _ in range(50)]

# --- Main game loop ---
while True:
    ret, frame = cap.read()
    if not ret: break
    frame = cv2.flip(frame, 1)
    hx, hy, shoot = get_hand_position(frame)

    if hx is not None and hy is not None:
        player_pos[0] += (hx - player_pos[0])*0.2
        player_pos[1] += (hy - player_pos[1])*0.2
    px, py = int(player_pos[0]), int(player_pos[1])

    # --- Continuous enemy spawn ---
    if len(enemies) < 12:
        enemy_choice = random.choices(["basic","fast","tank"], weights=[0.6,0.3,0.1])[0]
        enemies.append(spawn_enemy(enemy_choice))

    # --- Boss spawn every 60 seconds ---
    if time.time() - boss_timer > 60 and len(bosses) == 0:
        bosses.append(spawn_boss())
        boss_timer = time.time()

    # --- Spawn powerups every 5 seconds ---
    if time.time() - last_powerup_spawn > 5:
        powerups.append(spawn_powerup([random.randint(50,WIDTH-50), -25]))
        last_powerup_spawn = time.time()

    # --- Move enemies and drop bombs ---
    new_bombs = []
    for enemy in enemies[:]:
        if enemy["type"]=="basic":
            enemy["pos"][1] += 1.0
        elif enemy["type"]=="fast":
            enemy["pos"][1] += 1.5
            enemy["pos"][0] += enemy["direction"]*2
            if enemy["pos"][0]<0 or enemy["pos"][0]>WIDTH-50: enemy["direction"]*=-1
        elif enemy["type"]=="tank":
            enemy["pos"][1] += 0.7

        # Bombs
        if time.time() - enemy["bomb_timer"] >= 2: enemy["bomb_count"]=0; enemy["bomb_timer"]=time.time()
        if enemy["bomb_count"]<3:
            new_bombs.append({"pos":[enemy["pos"][0]+25, enemy["pos"][1]+50], "size":15})
            enemy["bomb_count"] += 1

        if enemy["pos"][1] > HEIGHT: enemies.remove(enemy)
    bombs.extend(new_bombs)

    # --- Move bosses ---
    new_bombs = []
    for boss in bosses[:]:
        boss["pos"][1] += 0.5
        if time.time() - boss["bomb_timer"] >= 2: boss["bomb_count"]=0; boss["bomb_timer"]=time.time()
        if boss["bomb_count"]<5:
            new_bombs.append({"pos":[boss["pos"][0]+60, boss["pos"][1]+100], "size":20})
            boss["bomb_count"] += 1
        # Laser sweep
        if time.time() - boss["laser_sweep_timer"] > 4:
            for x in range(0, WIDTH, 40):
                lasers.append({"pos":[x, boss["pos"][1]+120]})
            boss["laser_sweep_timer"] = time.time()
        if boss["pos"][1] > HEIGHT: bosses.remove(boss)
    bombs.extend(new_bombs)

    # --- Move bombs ---
    for bomb in bombs: bomb["pos"][1] += 2 + (time.time()-start_time)/30

    # --- Move lasers ---
    for laser in lasers: laser["pos"][1] -= 15

    # --- Fire laser ---
    if shoot and time.time() - last_laser_time > HIT_DELAY:
        lasers.append({"pos":[px+25, py]})
        if double_laser: lasers.append({"pos":[px+10, py]})
        pygame.mixer.Sound.play(laser_sound)
        last_laser_time = time.time()

    # --- Laser collision ---
    lasers_to_remove = []
    enemies_to_remove = []
    bosses_to_remove = []
    powerups_to_add = []

    for laser in lasers:
        for enemy in enemies:
            ex, ey = enemy["pos"]
            if ex < laser["pos"][0] < ex+50 and ey < laser["pos"][1] < ey+50:
                enemy["health"] -= 1
                lasers_to_remove.append(laser)
                add_particles(ex+25, ey+25)
                if enemy["health"]<=0:
                    enemies_to_remove.append(enemy)
                    powerups_to_add.append(spawn_powerup([ex+25, ey+25]))
                break
        for boss in bosses:
            bx, by = boss["pos"]
            if bx < laser["pos"][0] < bx+120 and by < laser["pos"][1] < by+120:
                boss["health"] -= 1
                lasers_to_remove.append(laser)
                add_particles(bx+60, by+60, (255,0,0))
                pygame.mixer.Sound.play(boss_hit_sound)
                if boss["health"]<=0:
                    bosses_to_remove.append(boss)
                    for _ in range(5):
                        powerups_to_add.append(spawn_powerup([bx+60, by+60]))
                break

    for laser in lasers_to_remove:
        if laser in lasers: lasers.remove(laser)
    for enemy in enemies_to_remove:
        if enemy in enemies:
            enemies.remove(enemy)
            score += 10
            pygame.mixer.Sound.play(explosion_sound)
    for boss in bosses_to_remove:
        if boss in bosses:
            bosses.remove(boss)
            score += 100

    bombs_to_remove = []
    for bomb in bombs:
        bx, by = bomb["pos"]
        if px < bx < px+50 and py < by < py+50:
            bombs_to_remove.append(bomb)
            if not shield_active:
                player_health -= 1
                pygame.mixer.Sound.play(explosion_sound)
                if player_health<=0:
                    cv2.putText(frame,"💥 GAME OVER",(150,240),cv2.FONT_HERSHEY_SIMPLEX,1.5,(0,0,255),3)
                    FRAME_WINDOW.image(frame, channels="BGR")
                    exit()
    for bomb in bombs_to_remove:
        if bomb in bombs: bombs.remove(bomb)

    # --- Powerups movement ---
    powerups_to_remove = []
    for p in powerups + powerups_to_add:
        p["pos"][1] += 2
        pxu, pyu = p["pos"]
        if px < pxu < px+50 and py < pyu < py+50:
            kind = p["kind"]
            if kind=="shield": shield_active=True; shield_timer=time.time()
            elif kind=="double_laser": double_laser=True; double_laser_timer=time.time()
            elif kind=="health": player_health=min(player_health+1,5)
            pygame.mixer.Sound.play(powerup_sound)
            powerups_to_remove.append(p)
        elif pyu > HEIGHT: powerups_to_remove.append(p)
    for p in powerups_to_remove:
        if p in powerups + powerups_to_add: 
            if p in powerups: powerups.remove(p)
            if p in powerups_to_add: powerups_to_add.remove(p)
    powerups.extend(powerups_to_add)

    # --- Shield / double laser timer ---
    if shield_active and time.time() - shield_timer > 5: shield_active=False
    if double_laser and time.time() - double_laser_timer > 5: double_laser=False

    # --- Update starfield ---
    for s in stars:
        s[1] += 2
        if s[1] > HEIGHT:
            s[0] = random.randint(0, WIDTH)
            s[1] = 0
    frame[:] = (0,0,20)
    for s in stars:
        cv2.circle(frame, (s[0], s[1]), 2, (255,255,255), -1)

    # --- Draw everything ---
    frame = overlay_image(frame, player_sprite, px, py)
    if shield_active: cv2.circle(frame,(px+25, py+25),30,(0,255,255),2)
    for enemy in enemies:
        sprite = tank_enemy_sprite if enemy["type"]=="tank" else enemy_sprite
        frame = overlay_image(frame, sprite, int(enemy["pos"][0]), int(enemy["pos"][1]))
    for boss in bosses: frame = overlay_image(frame, boss_sprite, int(boss["pos"][0]), int(boss["pos"][1]))
    for bomb in bombs: frame = overlay_image(frame, bomb_sprite, int(bomb["pos"][0]-7), int(bomb["pos"][1]-7))
    for laser in lasers: frame = overlay_image(frame, laser_sprite, int(laser["pos"][0]-2), int(laser["pos"][1]))
    for p in powerups + powerups_to_add: frame = overlay_image(frame, powerup_sprites[p["kind"]], int(p["pos"][0]-12), int(p["pos"][1]-12))
    for particle in particles[:]:
        x, y = particle["pos"]
        vx, vy = particle["vel"]
        particle["pos"][0] += vx
        particle["pos"][1] += vy
        cv2.circle(frame, (int(x), int(y)), 2, particle["color"], -1)
        if time.time() - particle["timer"] > 0.3: particles.remove(particle)

    cv2.putText(frame, f"Score: {score}", (10,30), cv2.FONT_HERSHEY_SIMPLEX,1,(255,255,255),2)
    cv2.putText(frame, f"Health: {player_health}", (10,60), cv2.FONT_HERSHEY_SIMPLEX,1,(0,255,0),2)

    FRAME_WINDOW.image(frame, channels="BGR")
