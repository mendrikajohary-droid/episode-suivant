import base64, json, os, pathlib, subprocess, textwrap, time, urllib.error, urllib.request

NUM = 2 + len(list(pathlib.Path("episodes").glob("ep*.json")))
STYLE = "2D animated style, cinematic night lighting, village in Madagascar without electricity. "
MIORA = "Miora, a 17-year-old Malagasy girl, short curly black hair, mustard yellow sweater, long dark green skirt. "
EPISODE1 = ("Dans un village sans électricité, une lumière s'allume chaque nuit dans la maison des Rakoto, "
            "vide depuis dix ans. Miora y entre, trouve une lampe encore chaude et une lettre à son nom, datée de demain.")

def gemini(modeles, corps):
    erreur = ""
    for tour in range(5):
        for modele in modeles:  # si un modèle est surchargé, on essaie le suivant
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                json.dumps(corps).encode(),
                {"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    parts = json.load(r)["candidates"][0]["content"]["parts"]
                print("Modèle utilisé :", modele)
                return parts
            except urllib.error.HTTPError as e:
                erreur = f"{modele} : {e.code} {e.read().decode()[:300]}"
            except (urllib.error.URLError, TimeoutError) as e:
                erreur = f"{modele} : {e}"
            print("Échec :", erreur, flush=True)
        if tour < 4:
            time.sleep(90)
    raise SystemExit(f"Gemini indisponible. Dernière erreur : {erreur}")

def scenario():
    avant = [f"Épisode 1 : {EPISODE1}"]
    for i in range(2, NUM):
        f = pathlib.Path(f"episodes/ep{i}.json")
        if not f.exists():
            raise SystemExit(f"Crée d'abord l'épisode {i}.")
        avant.append(f"Épisode {i} : " + " ".join(s["texte"] for s in json.loads(f.read_text())["scenes"]))
    demande = (
        "Tu écris la mini-série de mystère « La Dernière Lumière » (6 épisodes), en français, racontée par Miora. "
        f"Épisodes précédents :\n" + "\n".join(avant) +
        f"\nÉcris l'épisode {NUM}. " + ("C'est le dernier : résous le mystère." if NUM == 6 else "Finis sur un suspense.") +
        " Exactement 7 scènes, 110 à 140 mots au total, sans violence choquante. Réponds en JSON : "
        '{"titre": "...", "description": "...", "scenes": [{"texte": "phrase dite en français", '
        '"image": "visual description in English, no visible text", "miora": true}]}. '
        '"miora" vaut true seulement si Miora est visible.')
    parts = gemini(["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"], {"contents": [{"parts": [{"text": demande}]}],
                   "generationConfig": {"responseMimeType": "application/json"}})
    ep = json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
    if len(ep["scenes"]) != 7:
        raise SystemExit("Le scénario n'a pas 7 scènes, relance le robot.")
    return ep

def image(i, scene):
    prompt = STYLE + (MIORA if scene["miora"] else "") + scene["image"]
    url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}"
           "/ai/run/@cf/black-forest-labs/flux-2-klein-4b")
    r = subprocess.run(["curl", "-sS", "--max-time", "300", url,
                        "-H", f"Authorization: Bearer {os.environ['CLOUDFLARE_API_TOKEN']}",
                        "--form-string", f"prompt={prompt}",
                        "--form-string", "width=768", "--form-string", "height=1344"],
                       capture_output=True, text=True, check=True)
    rep = json.loads(r.stdout)
    if not rep.get("success"):
        raise SystemExit(f"Erreur Cloudflare : {rep.get('errors')}")
    pathlib.Path(f"image{i}.png").write_bytes(base64.b64decode(rep["result"]["image"]))

def ffmpeg(*a):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True)

def voix(textes):
    parts = gemini(["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"], {
        "contents": [{"parts": [{"text": "Lis d'une voix calme et mystérieuse : " + " ".join(textes)}]}],
        "generationConfig": {"responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}}}})
    son = next(p["inlineData"] for p in parts if "inlineData" in p)
    brut = base64.b64decode(son["data"])
    pathlib.Path("voix.brut").write_bytes(brut)
    mime = son.get("mimeType", "").lower()
    pcm = ("l16" in mime or "pcm" in mime) and brut[:4] != b"RIFF"
    ffmpeg(*(["-f", "s16le", "-ar", "24000", "-ac", "1"] if pcm else []), "-i", "voix.brut", "voix.wav")

def temps(s):
    ms = round(s * 1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"

def montage(textes):
    duree = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                  "format=duration", "-of", "csv=p=0", "voix.wav"]))
    total = sum(map(len, textes))
    cumul, debut, image_debut, srt, liste = 0, 0.0, 0, "", ""
    for i, t in enumerate(textes, 1):
        cumul += len(t)
        fin = duree * cumul / total
        n = round(fin * 25) - image_debut
        image_debut += n
        ffmpeg("-i", f"image{i}.png", "-vf",
               "scale=1440:2560:force_original_aspect_ratio=increase,crop=1440:2560,"
               "zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
               f":d={n}:s=720x1280:fps=25", "-frames:v", str(n), "-pix_fmt", "yuv420p", f"scene{i}.mp4")
        liste += f"file 'scene{i}.mp4'\n"
        srt += f"{i}\n{temps(debut)} --> {temps(fin)}\n{textwrap.fill(t, 30)}\n\n"
        debut = fin
    pathlib.Path("liste.txt").write_text(liste)
    pathlib.Path("sous-titres.srt").write_text(srt, encoding="utf-8")
    ffmpeg("-f", "concat", "-safe", "0", "-i", "liste.txt", "-i", "voix.wav", "-vf",
           "subtitles=sous-titres.srt:force_style='FontName=DejaVu Sans,FontSize=11,Bold=1,Outline=2,MarginV=50'",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "video.mp4")

if NUM > 6:
    raise SystemExit(0)  # série terminée
ep = scenario()
textes = [s["texte"] for s in ep["scenes"]]
for i, s in enumerate(ep["scenes"], 1):
    image(i, s)
voix(textes)
montage(textes)
pathlib.Path("publication.txt").write_text(
    f"La Dernière Lumière, épisode {NUM} : {ep['titre']}\n\n{ep['description']}\n"
    "Série animée créée avec l'IA.\n#miniserie #mystere #animation #madagascar\n", encoding="utf-8")
pathlib.Path("episodes").mkdir(exist_ok=True)
pathlib.Path(f"episodes/ep{NUM}.json").write_text(json.dumps(ep, ensure_ascii=False, indent=1), encoding="utf-8")
