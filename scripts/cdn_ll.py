#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cdn_ll.py — sources de remplacement de LOTTO AI CDN (18/12/2026).

Depuis le 06/12/2026 l'API PlayNow (/services2/lotto/…) ne répond plus en JSON et wclc.com a migré vers
lottospot.ca (appli JavaScript, 403 pour les robots). Ce module lit :
  • lottolore.com  — lotto649.html / lottomax.html + pages du mois (l649MMYY.html, lmaxMMYY.html) : numéros,
    complémentaire, Gold Ball (billet + lot), lot et gagnants de chaque catégorie, prochain tirage et gros lot ;
  • recoupement des numéros : national-lottery.com (6/49) et lottomaxnumbers.com (Lotto Max).
Sites non officiels : rien n'est publié si deux sites donnent des numéros différents pour une même date.
"""
import html as _html
import re
import subprocess
from datetime import date, datetime, timedelta, timezone

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
LL = "https://www.lottolore.com/"
GAMES = {"six49": dict(n=6, name="Lotto 6/49", page="lotto649.html", month="l649{:02d}{:02d}.html", free=3.0,
                       ranks=["6", "5+B", "5", "4", "3", "2+B", "2"]),
         "lmax": dict(n=7, name="Lotto Max", page="lottomax.html", month="lmax{:02d}{:02d}.html", free=6.0,
                      ranks=["7", "6+B", "6", "5+B", "5", "4+B", "4", "3+B", "3"])}
MONTHS = {m: i + 1 for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July",
                                           "August", "September", "October", "November", "December"])}


def curl(url, timeout=45):
    r = subprocess.run(["curl", "-sL", "--max-time", str(timeout), "-A", UA, url],
                       capture_output=True, timeout=timeout + 20)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""


def text(s):
    s = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", " ", s, flags=re.S)
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def today_ca():
    return datetime.now(timezone(timedelta(hours=-5))).date()


def top(game, d):
    return 49 if game == "six49" else (52 if d >= "2026-04-14" else 50)


def valid(game, d, nums, bonus):
    n = GAMES[game]["n"]
    return (len(nums) == n and len(set(nums + [bonus])) == n + 1 and all(1 <= v <= top(game, d) for v in nums + [bonus])
            and "2009-01-01" <= d <= (today_ca() + timedelta(days=1)).isoformat())


def money(s):
    return float(s.replace("$", "").replace(",", ""))


def parse(game, t):
    """Tirages d'une page lottolore (texte sans balises) → {date: tirage au format cdn_results, sans « draw »}."""
    g = GAMES[game]
    head = re.compile(r"\w{3}, (\w+) (\d{1,2}), (\d{4}) - " + re.escape(g["name"]) + " ")
    hs = list(head.finditer(t))
    out = {}
    for i, h in enumerate(hs):
        if h.group(1) not in MONTHS:
            continue
        day = f"{int(h.group(3)):04d}-{MONTHS[h.group(1)]:02d}-{int(h.group(2)):02d}"
        block = t[h.end():hs[i + 1].start() if i + 1 < len(hs) else len(t)]
        m = re.match(r"((?:\d{1,2} ){%d})Bonus (\d{1,2}) " % g["n"], block)
        if not m:
            continue
        nums, bonus = sorted(int(v) for v in m.group(1).split()), int(m.group(2))
        if not valid(game, day, nums, bonus):
            raise SystemExit(f"{game} {day} : numéros invalides chez lottolore {nums} + {bonus}")
        payouts = winners = None
        p = block.find("Prize Payouts")
        if p >= 0:
            rows = re.findall(r"\b\d(?:st|nd|rd|th) (\d(?: \+ Bonus)?) (\$[\d,]+(?:\.\d+)?|Free Ticket) ([\d,]+)(?= |$)", block[p:])
            labels = [r[0].replace(" + Bonus", "+B") for r in rows]
            if labels == g["ranks"]:
                winners = {k: int(r[2].replace(",", "")) for k, r in zip(g["ranks"], rows)}
                payouts = {}
                for k, r in zip(g["ranks"], rows):
                    v = g["free"] if r[1] == "Free Ticket" else money(r[1])
                    payouts[k] = v if winners[k] > 0 and v > 0 else None
                if sum(winners.values()) == 0:          # lots pas encore publiés : l'app attend
                    payouts = winners = None
        d = dict(date=day, numbers=nums, bonus=bonus, payouts=payouts, winners=winners)
        if game == "six49":
            gb = re.search(r"Guaranteed Prize Draw (White|Gold) Ball \$([\d.,]+)( MILLION)? \| (\d{8}-\d{2})", block)
            if gb:
                v = money(gb.group(2)) * (1e6 if gb.group(3) else 1)
                d["goldBall"] = dict(ticket=gb.group(4), gold=gb.group(1) == "Gold", prize=v if v > 0 else None)
        out[day] = d
    return out


def lottolore(game, months=2):
    """({date: tirage}, prochain) — prochain = {date, jackpot[, goldBallJackpot]} ou None."""
    g = GAMES[game]
    main = text(curl(LL + g["page"]))
    draws = parse(game, main)
    y, m = today_ca().year, today_ca().month
    for _ in range(months):
        for day, d in parse(game, text(curl(LL + g["month"].format(m, y % 100)))).items():
            cur = draws.get(day)
            if cur and (cur["numbers"], cur["bonus"]) != (d["numbers"], d["bonus"]):
                raise SystemExit(f"{game} {day} : deux pages lottolore en désaccord")
            if not cur or (cur["payouts"] is None and d["payouts"] is not None):
                draws[day] = d
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    nxt = None
    if game == "six49":
        j = re.search(r"Estimated Jackpot for \w+, (\w+) (\d{1,2}), (\d{4}) Classic Draw - \$([\d,]+) Gold Ball - \$([\d,]+)", main)
    else:
        j = re.search(r"Estimated Jackpot for \w+, (\w+) (\d{1,2}), (\d{4}) - \$([\d,]+)", main)
    if j and j.group(1) in MONTHS and draws:
        nd = f"{int(j.group(3)):04d}-{MONTHS[j.group(1)]:02d}-{int(j.group(2)):02d}"
        if nd > max(draws):                              # sinon l'en-tête n'est pas encore à jour
            nxt = {"date": nd, "jackpot": money(j.group(4))}
            if game == "six49":
                nxt["goldBallJackpot"] = money(j.group(5))
    return draws, nxt


def cross(game):
    """{date: (numéros, complémentaire)} d'après un deuxième site (recoupement). {} s'il ne répond pas."""
    out, today = {}, today_ca()
    try:
        if game == "six49":
            t = text(curl("https://www.national-lottery.com/canada-6-49/results"))
            for m in re.finditer(r"(?:Wednes|Satur|Mon|Tues|Thurs|Fri|Sun)day (\w+) (\d{1,2})(?: (\d{4}))? ((?:\d{1,2} ){7})", t):
                if m.group(1) not in MONTHS:
                    continue
                mo, dd = MONTHS[m.group(1)], int(m.group(2))
                yy = int(m.group(3)) if m.group(3) else (today.year if (mo, dd) <= (today.month, today.day + 1) else today.year - 1)
                v = [int(x) for x in m.group(4).split()]
                out[f"{yy:04d}-{mo:02d}-{dd:02d}"] = (sorted(v[:6]), v[6])
        else:
            t = text(curl("https://www.lottomaxnumbers.com/past-numbers"))
            for m in re.finditer(r"(\w+) (\d{1,2}) (\d{4}) (?:With Max Millions! )?(?:\d+x MaxPlus Draws )?((?:\d{1,2} ){8})\$", t):
                if m.group(1) not in MONTHS:
                    continue
                v = [int(x) for x in m.group(4).split()]
                out[f"{int(m.group(3)):04d}-{MONTHS[m.group(1)]:02d}-{int(m.group(2)):02d}"] = (sorted(v[:7]), v[7])
    except Exception:
        return {}
    return {d: v for d, v in out.items() if valid(game, d, v[0], v[1])}


def checked(game, recent=4):
    """lottolore recoupé : (tirages, prochain, nombre de tirages recoupés). Erreur si désaccord."""
    draws, nxt = lottolore(game)
    if not draws:
        raise SystemExit(f"{game} : lottolore ne donne aucun tirage")
    w, agreed = cross(game), 0
    for day in sorted(draws, reverse=True)[:recent]:
        if day in w:
            if w[day] != (draws[day]["numbers"], draws[day]["bonus"]):
                raise SystemExit(f"{game} {day} : lottolore {draws[day]['numbers']}+{draws[day]['bonus']} ≠ 2e site {w[day]}")
            agreed += 1
    if w and agreed == 0 and max(w) >= min(sorted(draws, reverse=True)[:recent]):
        raise SystemExit(f"{game} : aucun tirage commun avec le 2e site ({sorted(w)[-3:]})")
    return draws, nxt, agreed


if __name__ == "__main__":
    import json
    for g in GAMES:
        d, n, a = checked(g)
        print(g, len(d), "tirages,", a, "recoupés, prochain", n)
        print(json.dumps(d[max(d)]))
