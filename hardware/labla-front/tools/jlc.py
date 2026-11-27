#!/usr/bin/env python3
"""Search the JLCPCB parts catalogue: jlc.py 'keyword' [n]  -> code, type (BASIC/ext), stock, price, package, model."""
import json, sys, urllib.request
def search(kw, n=12):
    req = urllib.request.Request('https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList',
        data=json.dumps({"keyword": kw, "currentPage": 1, "pageSize": n}).encode(), headers={'Content-Type': 'application/json'})
    d = json.load(urllib.request.urlopen(req, timeout=30))
    out = []
    for c in (d.get("data") or {}).get("componentPageInfo", {}).get("list") or []:
        lt = c.get("componentLibraryType")
        typ = "BASIC" if lt == "base" else ("pref" if c.get("preferredComponentFlag") else "ext")
        pr = c.get("componentPrices") or [{}]
        out.append(dict(code=c["componentCode"], typ=typ, stock=c.get("stockCount", 0), price=pr[-1].get("productPrice"),
                        pkg=c.get("componentSpecificationEn"), model=c.get("componentModelEn"), brand=c.get("componentBrandEn"),
                        desc=(c.get("describe") or "")[:70]))
    return out
if __name__ == "__main__":
    for r in search(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 12):
        print(f"{r['code']:>10} {r['typ']:5} {r['stock']:>8} ${r['price']!s:7} {str(r['pkg'])[:12]:12} {r['brand'][:12]:12} {r['model'][:24]:24} {r['desc']}")
