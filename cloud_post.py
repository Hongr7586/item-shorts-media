"""클라우드용(컴퓨터 꺼져 있어도): 이건뭐야 채널에서 공개된 영상마다
 1) 유튜브에 번호 안내 댓글 (없으면, 실행할 때마다)
 2) 쓰레드·페이스북 페이지·인스타그램 릴스에 같은 영상 게시 — 7·8·17시(한국)에 플랫폼마다 1편씩 = 하루 3편.
환경 변수: YT_TOKEN_ITEM_JSON (secrets/token.json), THREADS_TOKEN (secrets/threads_token.txt),
           FB_PAGE_TOKEN (secrets/fb_tokens.json 의 page_token). 없는 플랫폼은 건너뜀.
인스타는 페이스북 페이지에 연결된 프로페셔널 계정이 있을 때만.
번호는 유튜브 설명의 '→ N번' 줄, 영상은 깃허브 릴리스(media_push.py가 올림)에서.
사용: python cloud_post.py [--dry-run] [--force-hour]
  --dry-run: 업로드·처리까지만 하고 게시·댓글 안 함 / --force-hour: 시각 제한 무시(시험용)"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

DRY = "--dry-run" in sys.argv
PROFILE = "link.inpock.co.kr/whatisthis99"
NOTE = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
MEDIA = "https://github.com/Hongr7586/item-shorts-media/releases/download/{}/video.mp4"
FB_PAGE = "1317706144752883"  # 페이스북 페이지 "이건뭐야?"
POST_HOURS = (7, 8, 17)
if datetime.now(timezone(timedelta(hours=9))).date().isoformat() == "2026-12-14":
    POST_HOURS = (11, 12, 17)  # 첫날만 예외
KST = timezone(timedelta(hours=9))
now = datetime.now(KST)
HOUR_OK = now.hour in POST_HOURS or "--force-hour" in sys.argv


def api(base, path, token, method="GET", **params):
    params["access_token"] = token
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(base + path + ("?" + q if method == "GET" else ""),
                                 data=None if method == "GET" else q.encode(), method=method)
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{base} 오류 {e.code}: {e.read().decode()[:300]}") from None


def wait(check, done, bad, what):
    """영상 처리 기다림 (최대 약 6분). 끝난 상태값을 돌려줌."""
    for _ in range(40):
        st = check()
        if st in done or st in bad:
            return st
        time.sleep(10)
    return f"{what} 시간 초과"


def is_today(ts):
    return datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).astimezone(KST).date() \
        == now.date()


# --- 플랫폼 준비: (이름, 이미 올린 글 텍스트, 오늘 올린 수, 올리는 함수) ---
platforms = []
if os.environ.get("THREADS_TOKEN"):
    T, TT = "https://graph.threads.net/v1.0/", os.environ["THREADS_TOKEN"]
    me = api(T, "me", TT, fields="id")["id"]
    mine = api(T, f"{me}/threads", TT, fields="text,timestamp", limit=100).get("data", [])

    def post_threads(vid, text):
        c = api(T, f"{me}/threads", TT, "POST", media_type="VIDEO", video_url=MEDIA.format(vid),
                text=text[:500], topic_tag="신박템")["id"]
        st = wait(lambda: api(T, c, TT, fields="status")["status"], ("FINISHED",), ("ERROR", "EXPIRED"), "쓰레드")
        if st == "FINISHED" and not DRY:
            api(T, f"{me}/threads_publish", TT, "POST", creation_id=c)
        return st
    platforms.append(["쓰레드", " ".join(p.get("text", "") for p in mine),
                      sum("youtu.be/" in p.get("text", "") and is_today(p["timestamp"]) for p in mine), post_threads])

if os.environ.get("FB_PAGE_TOKEN"):
    G, FT = "https://graph.facebook.com/v21.0/", os.environ["FB_PAGE_TOKEN"]
    vids_fb = api(G, f"{FB_PAGE}/videos", FT, fields="description,created_time", limit=100).get("data", [])

    def post_fb(vid, text):
        if DRY:
            return "DRY(페이스북은 시험 업로드 없음)"
        api("https://graph-video.facebook.com/v21.0/", f"{FB_PAGE}/videos", FT, "POST",
            file_url=MEDIA.format(vid), description=text)
        return "FINISHED"
    platforms.append(["페이스북", " ".join(p.get("description", "") for p in vids_fb),
                      sum("youtu.be/" in p.get("description", "") and is_today(p["created_time"]) for p in vids_fb),
                      post_fb])

    ig = api(G, FB_PAGE, FT, fields="instagram_business_account").get("instagram_business_account", {}).get("id")
    if ig:
        ig_media = api(G, f"{ig}/media", FT, fields="caption,timestamp", limit=100).get("data", [])

        def post_ig(vid, text):
            c = api(G, f"{ig}/media", FT, "POST", media_type="REELS", video_url=MEDIA.format(vid),
                    caption=text, share_to_feed="true")["id"]
            st = wait(lambda: api(G, c, FT, fields="status_code")["status_code"], ("FINISHED",),
                      ("ERROR", "EXPIRED"), "인스타")
            if st == "FINISHED" and not DRY:
                api(G, f"{ig}/media_publish", FT, "POST", creation_id=c)
            return st
        platforms.append(["인스타", " ".join(p.get("caption", "") for p in ig_media),
                          sum("youtu.be/" in p.get("caption", "") and is_today(p["timestamp"]) for p in ig_media),
                          post_ig])
    else:
        print("인스타: 페이스북 페이지에 연결된 인스타 계정이 없어 건너뜀")

for p in platforms:
    p.append(HOUR_OK and p[2] < len(POST_HOURS))  # 이번 실행에 1편 올릴 수 있는지
    print(f"{p[0]}: 지금 {now:%H}시, 오늘 {p[2]}편 →", "1편 올림" if p[4] else "이번엔 안 올림")

# --- 유튜브 공개 영상 돌기 (오래된 것부터) ---
creds = Credentials.from_authorized_user_info(json.loads(os.environ["YT_TOKEN_ITEM_JSON"]))
if not creds.valid:
    creds.refresh(Request())
yt = build("youtube", "v3", credentials=creds)
ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
my_id, uploads = ch["id"], ch["contentDetails"]["relatedPlaylists"]["uploads"]
ids = [i["contentDetails"]["videoId"] for i in
       yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50).execute()["items"]]

n_comment, n_post = 0, {p[0]: 0 for p in platforms}
vids = yt.videos().list(part="snippet,status", id=",".join(ids)).execute()["items"]
for v in sorted(vids, key=lambda v: v["snippet"]["publishedAt"]):
    if v["status"]["privacyStatus"] != "public":
        continue
    nos = re.findall(r"→ (\d+)번", v["snippet"]["description"])
    if not nos:
        continue
    n = f"{nos[0]}번" if len(nos) == 1 else f"{nos[0]}~{nos[-1]}번"

    threads = yt.commentThreads().list(part="snippet", videoId=v["id"], maxResults=100).execute()["items"]
    if not any(t["snippet"]["topLevelComment"]["snippet"].get("authorChannelId", {}).get("value") == my_id
               and "프로필 링크" in t["snippet"]["topLevelComment"]["snippet"]["textOriginal"] for t in threads):
        print("댓글:", v["snippet"]["title"], n)
        if not DRY:
            yt.commentThreads().insert(part="snippet", body={"snippet": {"videoId": v["id"], "topLevelComment": {
                "snippet": {"textOriginal": f"해당 상품은 프로필 링크({PROFILE}) 들어가서 {n} 검색하면 나옵니다 🛒\n\n{NOTE}"}}}}
            ).execute()
            n_comment += 1

    title = re.sub(r"\s*#\S+", "", v["snippet"]["title"]).strip()
    text = f"{title}\n\n🛒 제품은 {PROFILE} 에서 {n} 검색\n▶ 유튜브: youtu.be/{v['id']}\n\n{NOTE}"
    for p in platforms:
        name, posted, _, post, ok = p
        if ok and f"youtu.be/{v['id']}" not in posted:
            p[4] = False  # 플랫폼마다 한 번 실행에 1편만
            try:
                st = post(v["id"], text + ("\n\n#신박템 #꿀템 #살림템 #생활꿀팁 #쿠팡추천" if name != "쓰레드" else ""))
            except RuntimeError as e:
                st = str(e)
            print(f"{name}:", title, st)
            n_post[name] += st == "FINISHED" and not DRY
print(f"새 댓글 {n_comment}개, 새 게시", n_post)
