import json, os, pathlib, subprocess, urllib.request

def buffer(requete, variables=None):
    req = urllib.request.Request("https://api.buffer.com",
        json.dumps({"query": requete, "variables": variables or {}}).encode(),
        {"Content-Type": "application/json", "User-Agent": "episode-suivant",
         "Authorization": f"Bearer {os.environ['BUFFER_API_KEY']}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        rep = json.load(r)
    if rep.get("errors"):
        raise SystemExit(f"Erreur Buffer : {rep['errors']}")
    return rep["data"]

texte = pathlib.Path("publication.txt").read_text(encoding="utf-8")
titre = texte.splitlines()[0][:100]

# Buffer a besoin d'une adresse publique : la vidéo est déposée dans les "Releases" du projet.
tag = f"video-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
subprocess.run(["gh", "release", "create", tag, "video.mp4", "--title", titre, "--notes", ""], check=True)
url = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/{tag}/video.mp4"

canaux = []
for org in buffer("query { account { organizations { id } } }")["account"]["organizations"]:
    canaux += buffer("query($i: ChannelsInput!) { channels(input: $i) { id service } }",
                     {"i": {"organizationId": org["id"]}})["channels"]
canaux = [c for c in canaux if c["service"] in ("youtube", "tiktok")]
if not canaux:
    raise SystemExit("Aucun compte YouTube ou TikTok trouvé dans Buffer.")

METADONNEES = {
    "youtube": {"title": titre, "categoryId": "24", "privacy": "public",
                "madeForKids": False, "isAiGenerated": True},
    "tiktok": {"isAiGenerated": True},
}
echecs = []
for c in canaux:
    try:
        rep = buffer("mutation($i: CreatePostInput!) { createPost(input: $i) { "
                     "... on PostActionSuccess { post { id } } ... on MutationError { message } } }",
                     {"i": {"channelId": c["id"], "text": texte, "schedulingType": "automatic",
                            "mode": "shareNow", "assets": [{"video": {"url": url}}],
                            "metadata": {c["service"]: METADONNEES[c["service"]]}}})["createPost"]
        if "post" not in rep:
            raise SystemExit(rep.get("message"))
        pathlib.Path("publie.ok").write_text("ok")
        print("Envoyé :", c["service"])
    except (Exception, SystemExit) as e:
        echecs.append(f"{c['service']} : {e}")
if echecs:
    raise SystemExit("\n".join(echecs))
