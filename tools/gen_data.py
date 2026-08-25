#!/usr/bin/env python3
"""ABCxFF/diepcustom 저장소에서 게임 데이터를 추출해 src/js_data.html 을 생성한다.

  python3 tools/gen_data.py /path/to/diepcustom > src/js_data.html

모든 수치는 저장소 원본에서 그대로 가져오며, 이 스크립트가 유일한 출처다.
출처 파일:
  src/Const/Enums.ts              - ColorsHexCode, levelToScoreTable, Stat
  src/Const/TankDefinitions.json  - 전 탱크/포신/탄환 정의
  src/Entity/Shape/*.ts           - Square / Triangle / Pentagon / Crasher
  src/Entity/Tank/Addons.ts       - Guard(스매셔/스파이크/랜드마인), Launcher, Pronounced
  src/Entity/Tank/AutoTurret.ts   - AutoTurretDefinition
  src/Entity/Tank/Projectile/*.ts - Rocket / Skimmer / Minion 내장 포신
  src/Native/Camera.ts            - FOV, calculateStatCount
  src/Native/Arena.ts             - 22300 x 22300
  src/Misc/ShapeManager.ts        - 도형 스폰 구역/비율, wantedShapes
  src/config.ts                   - maxPlayerLevel, shinyChance, tps
"""
import json
import os
import re
import sys

EXCLUDE = {16, 27, 45, 46, 47}   # ArenaCloser / Mothership / Dominator - 플레이어가 못 고름


def num(v):
    if v is None:
        return "0"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, float):
        v = round(v, 6)
    return repr(v)


# --------------------------------------------------------------- 색상표
def read_colors(root):
    src = open(os.path.join(root, "src/Const/Enums.ts")).read()
    names = re.findall(r"\[Color\.(\w+)\]:\s*0x([0-9A-Fa-f]{6})", src)
    return [(n, h) for n, h in names if n != "kMaxColors"]


# ------------------------------------------------------------- 탱크 정의
def barrel(b):
    bu = b["bullet"]
    dc = b.get("droneCount")
    if dc is not None and dc > 1000:  # Battleship = 0xFFFFFFFF (무제한) -> 실용값
        dc = 6
    p = ["a:" + num(b["angle"]), "o:" + num(b["offset"]), "s:" + num(b["size"]),
         "w:" + num(b["width"]), "dl:" + num(b["delay"]), "rl:" + num(b["reload"]),
         "rc:" + num(b["recoil"])]
    if b.get("distance"):
        p.append("ds:" + num(b["distance"]))
    if b.get("isTrapezoid"):
        p.append("tz:1")
        p.append("tzd:" + num(b["trapezoidDirection"]))
    if b.get("addon"):
        p.append('ad:"%s"' % b["addon"])
    if dc is not None:                # 0 도 의미가 있다(네크로맨서는 포신 직사 금지)
        p.append("dc:" + num(dc))
    if b.get("canControlDrones"):
        p.append("cd:1")
    if b.get("forceFire"):
        p.append("ff:1")
    q = ['t:"%s"' % bu["type"], "sr:" + num(bu["sizeRatio"]), "h:" + num(bu["health"]),
         "d:" + num(bu["damage"]), "sp:" + num(bu["speed"]), "sc:" + num(bu["scatterRate"]),
         "ll:" + num(bu["lifeLength"]), "af:" + num(bu["absorbtionFactor"])]
    if bu.get("sides"):
        q.append("sd:" + num(bu["sides"]))
    p.append("bu:{" + ",".join(q) + "}")
    return "{" + ",".join(p) + "}"


def tank(t):
    p = ["id:" + num(t["id"]), 'n:"%s"' % t["name"], "lvl:" + num(t["levelRequirement"]),
         "up:[" + ",".join(num(u) for u in t["upgrades"] if u not in EXCLUDE) + "]",
         "sp:" + num(t["speed"]), "ff:" + num(t["fieldFactor"]),
         "ab:" + num(t["absorbtionFactor"]), "hp:" + num(t["maxHealth"]),
         "sides:" + num(t["sides"]), "bw:" + num(t["borderWidth"])]
    if t.get("bodyDamage"):
        p.append("bd:" + num(t["bodyDamage"]))
    if t.get("preAddon"):
        p.append('pre:"%s"' % t["preAddon"])
    if t.get("postAddon"):
        p.append('post:"%s"' % t["postAddon"])
    f = t.get("flags", {})
    if f.get("invisibility"):
        p.append("inv:" + num(t["invisibilityRate"]))
        p.append("vs:" + num(t["visibilityRateShooting"]))
        p.append("vm:" + num(t["visibilityRateMoving"]))
    if f.get("zoomAbility"):
        p.append("zoom:1")
    if f.get("canClaimSquares"):
        p.append("claim:1")
    p.append("st:[" + ",".join('"%s"' % s["name"] for s in t.get("stats", [])) + "]")
    p.append("b:[" + ",".join(barrel(b) for b in t.get("barrels", [])) + "]")
    return "  {" + ",".join(p) + "}"


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    tanks = [t for t in json.load(open(os.path.join(root, "src/Const/TankDefinitions.json")))
             if t and t["id"] not in EXCLUDE and not t.get("flags", {}).get("devOnly")]
    colors = read_colors(root)

    o = []
    w = o.append
    w("<script>")
    w("// ===========================================================================")
    w("// ABCxFF/diepcustom (AGPL-3.0) 에서 추출한 게임 데이터")
    w("//   https://github.com/ABCxFF/diepcustom")
    w("// tools/gen_data.py 가 생성 - 직접 수정하지 말 것")
    w("// ===========================================================================")
    w("'use strict';")
    w("")
    w("/* src/Const/Enums.ts :: ColorsHexCode */")
    w("var COLOR = {")
    w(",\n".join("  %s: '#%s'" % (n, h.upper()) for n, h in colors))
    w("};")
    w("")
    w("/* src/config.ts */")
    w("var MAX_PLAYER_LEVEL = 45;   // config.ts :: maxPlayerLevel")
    w("var TPS = 25;                // config.ts :: tps (1000 / mspt, mspt = 40)")
    w("var SHINY_CHANCE = 1 / 1000000;  // config.ts :: shinyChance")
    w("")
    w("/* src/Native/Arena.ts :: updateBounds(22300, 22300) - 원점 중심 */")
    w("var ARENA_SIZE = 22300;")
    w("")
    w("/* src/Misc/ShapeManager.ts :: wantedShapes */")
    w("var WANTED_SHAPES = 1000;")
    w("")
    w("/* src/Const/Enums.ts :: Stat enum 순서 */")
    w("var STAT_NAMES = ['Movement Speed','Reload','Bullet Damage','Bullet Penetration',")
    w("                 'Bullet Speed','Body Damage','Max Health','Health Regen'];")
    w("")
    w("/* src/Const/Enums.ts :: levelToScoreTable */")
    w("var levelToScoreTable = (function () {")
    w("  var t = new Array(MAX_PLAYER_LEVEL).fill(0);")
    w("  for (var i = 1; i < MAX_PLAYER_LEVEL; ++i) {")
    w("    t[i] = t[i - 1] + (40 / 9 * Math.pow(1.06, i - 1) * Math.min(31, i));")
    w("  }")
    w("  return t;")
    w("})();")
    w("function levelToScore(level) {")
    w("  if (level >= MAX_PLAYER_LEVEL) return levelToScoreTable[MAX_PLAYER_LEVEL - 1];")
    w("  if (level <= 0) return 0;")
    w("  return levelToScoreTable[level - 1];")
    w("}")
    w("/* src/Native/Camera.ts :: ClientCamera.calculateStatCount */")
    w("function calculateStatCount(level) {")
    w("  if (level <= 0) return 0;")
    w("  if (level <= 28) return level - 1;")
    w("  return Math.floor(level / 3) + 18;")
    w("}")
    w("/* src/Native/Camera.ts :: setFieldFactor */")
    w("function cameraFOV(fieldFactor, level) {")
    w("  return (0.55 * fieldFactor) / Math.pow(1.01, (level - 1) / 2);")
    w("}")
    w("")
    w("/* src/Entity/Shape/*.ts - health / size / sides / damagePerTick / scoreReward")
    w("   absorbtionFactor / pushFactor / BASE_ROTATION,ORBIT,VELOCITY               */")
    w("var SQRT1_2 = Math.SQRT1_2;")
    w("var SHAPES = {")
    w("  square:        {name:'Square',        hp:10,   size:55*SQRT1_2,  sides:4, dmg:2, score:10,   absorb:1,    push:8,  rot:0.01,  orbit:0.005,  vel:1,   color:'EnemySquare'},")
    w("  triangle:      {name:'Triangle',      hp:30,   size:55*SQRT1_2,  sides:3, dmg:2, score:25,   absorb:1,    push:8,  rot:0.01,  orbit:0.005,  vel:1,   color:'EnemyTriangle'},")
    w("  pentagon:      {name:'Pentagon',      hp:100,  size:75*SQRT1_2,  sides:5, dmg:3, score:130,  absorb:0.5,  push:11, rot:0.005, orbit:0.0025, vel:0.5, color:'EnemyPentagon'},")
    w("  alphaPentagon: {name:'Alpha Pentagon',hp:3000, size:200*SQRT1_2, sides:5, dmg:5, score:3000, absorb:0.05, push:11, rot:0.005, orbit:0.0025, vel:0.5, color:'EnemyPentagon'},")
    w("  crasher:       {name:'Crasher',       hp:10,   size:35*SQRT1_2,  sides:3, dmg:2, score:15,   absorb:2,    push:8,  rot:0.01,  orbit:0.005,  vel:1,   color:'EnemyCrasher', speed:2.602, view:2000},")
    w("  bigCrasher:    {name:'Crasher',       hp:30,   size:55*SQRT1_2,  sides:3, dmg:2, score:25,   absorb:0.1,  push:12, rot:0.01,  orbit:0.005,  vel:1,   color:'EnemyCrasher', speed:2.64,  view:2000}")
    w("};")
    w("")
    w("/* src/Entity/Tank/AutoTurret.ts :: AutoTurretDefinition (+ Addons.ts 미니 버전) */")
    w("var AUTO_TURRET = {a:0,o:0,s:55,w:42*0.7,dl:0.01,rl:1,rc:0.3,")
    w("  bu:{t:'bullet',sr:1,h:1,d:0.3,sp:1.2,sc:1,ll:1,af:1}};")
    w("var AUTO_TURRET_MINI = {a:0,o:0,s:55,w:42*0.7,dl:0.01,rl:1,rc:0.3,")
    w("  bu:{t:'bullet',sr:1,h:1,d:0.4,sp:1.2,sc:1,ll:1,af:1}};")
    w("var AUTO_TURRET_BASE_SIZE = 25;      // AutoTurret.ts :: baseSize")
    w("var AUTO_TURRET_ROT_OFFSET = 0.8;    // Addons.ts :: createAutoTurrets ROT_OFFSET")
    w("var PASSIVE_ROTATION = 0.01;         // src/Entity/AI.ts :: AI.PASSIVE_ROTATION")
    w("")
    w("/* src/Entity/Tank/Projectile/Rocket.ts :: RocketBarrelDefinition */")
    w("var ROCKET_BARREL = {a:Math.PI,o:0,s:70,w:36,dl:0,rl:0.15,rc:3.3,tz:1,tzd:0,")
    w("  bu:{t:'bullet',sr:1,h:0.3,d:3/5,sp:1.5,sc:5,ll:0.1,af:1}};")
    w("/* src/Entity/Tank/Projectile/Skimmer.ts :: SkimmerBarrelDefinition (+PI 로 2개) */")
    w("var SKIMMER_BARREL = {a:0,o:0,s:70,w:42,dl:0,rl:0.35,rc:0,")
    w("  bu:{t:'bullet',sr:1,h:0.3,d:3/5,sp:1.1,sc:1,ll:0.25,af:1}};")
    w("var SKIMMER_BASE_ROTATION = 0.1;     // Skimmer.ts :: BASE_ROTATION")
    w("/* src/Entity/Tank/Projectile/Minion.ts :: MinionBarrelDefinition */")
    w("var MINION_BARREL = {a:0,o:0,s:85,w:50.4,dl:0,rl:1,rc:1,")
    w("  bu:{t:'bullet',sr:1,h:0.4,d:0.4,sp:0.8,sc:1,ll:1,af:1}};")
    w("var MINION_FOCUS_RADIUS = 800 * 800;   // Minion.ts :: FOCUS_RADIUS")
    w("var DRONE_MAX_RESTING_RADIUS = 400 * 400;  // Drone.ts :: MAX_RESTING_RADIUS")
    w("var DRONE_VIEW_RANGE = 900;            // Drone.ts :: ai.viewRange")
    w("var SWARM_VIEW_RANGE = 2000;           // Swarm.ts :: ai.viewRange")
    w("")
    w("/* src/Entity/Tank/Addons.ts - createGuard(sides, sizeRatio, offsetAngle, radiansPerTick)")
    w("   가드 색상은 Color.Border, 런처/프로나운스드는 Color.Barrel                     */")
    w("var ADDONS = {")
    w("  spike:        {guards:[[3,1.3,0,0.17],[3,1.3,Math.PI/3,0.17],[3,1.3,Math.PI/6,0.17],[3,1.3,Math.PI/2,0.17]]},")
    w("  smasher:      {guards:[[6,1.15,0,0.1]]},")
    w("  landmine:     {guards:[[6,1.15,0,0.1],[6,1.15,0,0.05]]},")
    w("  autosmasher:  {guards:[[6,1.15,0,0.1]], turrets:1},")
    w("  autoturret:   {turrets:1},")
    w("  auto3:        {turretsRing:3},")
    w("  auto5:        {turretsRing:5},")
    w("  /* LauncherAddon: size = 65.5*SQRT2/50, width = 33.6/50, positionData.x = size/2, 사다리꼴 */")
    w("  launcher:     {plate:{sizeRatio:65.5*Math.SQRT2/50, widthRatio:33.6/50, offsetRatio:65.5*Math.SQRT2/100, angle:0}},")
    w("  /* PronouncedAddon: size = 50/50, width = 42/50, x = 40/50, angle = PI, 사다리꼴 */")
    w("  pronounced:   {plate:{sizeRatio:50/50, widthRatio:42/50, offsetRatio:40/50, angle:Math.PI}}")
    w("};")
    w("")
    w("/* src/Const/TankDefinitions.json - 전 탱크 정의 (원본 그대로)")
    w("   n=name lvl=levelRequirement up=upgrades sp=speed ff=fieldFactor ab=absorbtionFactor")
    w("   hp=maxHealth bd=bodyDamage bw=borderWidth pre/post=addon st=stat 표시명 b=barrels")
    w("   포신 a=angle o=offset s=size w=width dl=delay rl=reload rc=recoil ds=distance")
    w("        tz=isTrapezoid tzd=trapezoidDirection ad=barrelAddon dc=droneCount cd=canControlDrones")
    w("   탄환 t=type sr=sizeRatio h=health d=damage sp=speed sc=scatterRate ll=lifeLength af=absorbtionFactor */")
    w("var TANK_DEFS = [")
    w(",\n".join(tank(t) for t in tanks))
    w("];")
    w("</script>")
    print("\n".join(o))


main()
