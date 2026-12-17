"""Writes docs/diagrams/architecture.drawio (9 pages). Run: python scripts/generate_diagrams.py
Export: draw.io -x -f png -p <page, from 1> -o docs/diagrams/<n>.png docs/diagrams/architecture.drawio
"""

import pathlib
from xml.sax.saxutils import escape

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "diagrams" / "architecture.drawio"

# One color meaning on every page
OURS = "#1971C2"  # built in this repo
EXT = "#E8590C"  # outside systems and people's tools
DATA = "#2B8A3E"  # data stores, queues, caches
INFRA = "#495057"  # hosting, CI, network
RED = "#C92A2A"  # failure path
GREY = "#868E96"
FILL = {OURS: "#E7F5FF", EXT: "#FFF4E6", DATA: "#EBFBEE", INFRA: "#F1F3F5", RED: "#FFF5F5"}

# AWS architecture icon colors (official categories)
AWS_COMPUTE = "#ED7100"
AWS_DB = "#C925D1"
AWS_STORAGE = "#7AA116"
AWS_NET = "#8C4FFF"
AWS_SEC = "#DD344C"
AWS_MGMT = "#E7157B"
AWS_APP = "#E7157B"


class Page:
    def __init__(self, key, name, w=1500, h=900):
        self.key, self.name, self.w, self.h = key, name, w, h
        self.cells, self.n = [], 1

    def id(self):
        self.n += 1
        return f"{self.key}{self.n}"

    def add(self, style, value="", x=0, y=0, w=120, h=60, parent="1", edge=False, src=None, tgt=None, points=None):
        cid = self.id()
        a = f'id="{cid}" value="{escape(value, {chr(34): "&quot;"})}" style="{style}" parent="{parent}"'
        if edge:
            a += ' edge="1"' + (f' source="{src}"' if src else "") + (f' target="{tgt}"' if tgt else "")
            pts = ""
            if points:
                pts = '<Array as="points">' + "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points) + "</Array>"
            geo = f'<mxGeometry relative="1" as="geometry">{pts}</mxGeometry>'
        else:
            a += ' vertex="1"'
            geo = f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
        self.cells.append(f"<mxCell {a}>{geo}</mxCell>")
        return cid

    def title(self, text, sub=""):
        self.add("text;html=1;fontSize=20;fontStyle=1;align=left;verticalAlign=middle;", text, 40, 16, 1000, 32)
        if sub:
            self.add(
                "text;html=1;fontSize=12;fontColor=#495057;align=left;verticalAlign=middle;", sub, 40, 46, 1300, 22
            )

    def box(self, label, x, y, w, h, color, bold=False, size=12):
        return self.add(
            f"rounded=1;arcSize=8;html=1;whiteSpace=wrap;fillColor={FILL.get(color, '#FFFFFF')};strokeColor={color};"
            f"strokeWidth=1.5;fontSize={size};{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def db(self, label, x, y, w=120, h=74, color=DATA):
        return self.add(
            f"shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=10;html=1;whiteSpace=wrap;fillColor={FILL[color]};"
            f"strokeColor={color};strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def queue(self, label, x, y, w=150, h=48):
        return self.add(
            f"shape=mxgraph.basic.layered_rect;dx=8;html=1;whiteSpace=wrap;fillColor={FILL[DATA]};strokeColor={DATA};"
            "strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def redis(self, label, x, y, size=54):
        # Official Redis logo shape from the draw.io "mscae" / "cisco" set is not stable; use the AWS ElastiCache icon.
        return self.aws("elasticache_for_redis", label, x, y, AWS_DB, size)

    def group(self, label, x, y, w, h, color, dashed=True):
        return self.add(
            f"rounded=1;arcSize=3;html=1;fillColor=none;{'dashed=1;' if dashed else ''}strokeColor={color};strokeWidth=2;"
            f"verticalAlign=top;align=left;spacingLeft=10;spacingTop=4;fontStyle=1;fontColor={color};fontSize=12;",
            label,
            x,
            y,
            w,
            h,
        )

    def aws_group(self, kind, label, x, y, w, h, stroke, dashed=False):
        icons = {
            "cloud": "group_aws_cloud_alt",
            "region": "group_region",
            "vpc": "group_vpc2",
            "public": "group_security_group",
            "private": "group_security_group",
            "az": None,
        }
        icon = icons.get(kind)
        style = (
            f"points=[];outlineConnect=0;html=1;whiteSpace=wrap;fontSize=12;fontStyle=1;container=1;collapsible=0;"
            f"recursiveResize=0;shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.{icon};strokeColor={stroke};fillColor=none;"
            f"verticalAlign=top;align=left;spacingLeft=30;fontColor={stroke};{'dashed=1;' if dashed else 'dashed=0;'}"
            if icon
            else f"rounded=0;html=1;fillColor=none;dashed=1;strokeColor={stroke};verticalAlign=top;align=center;fontColor={stroke};fontSize=12;fontStyle=1;"
        )
        return self.add(style, label, x, y, w, h)

    def aws(self, res, label, x, y, color, size=54):
        return self.add(
            f"sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;fillColor={color};strokeColor=#ffffff;dashed=0;"
            f"verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;"
            f"shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{res};labelBackgroundColor=#FFFFFF;",
            label,
            x,
            y,
            size,
            size,
        )

    def person(self, label, x, y):
        return self.add(
            "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;outlineConnect=0;fontSize=12;"
            "strokeColor=#343A40;fillColor=#FFFFFF;",
            label,
            x,
            y,
            30,
            56,
        )

    def arrow(self, s, t, label="", color=GREY, dashed=False, points=None, both=False):
        return self.add(
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;strokeColor={color};strokeWidth=1.5;"
            f"fontSize=10;labelBackgroundColor=#FFFFFF;{'dashed=1;' if dashed else ''}{'startArrow=block;startFill=1;' if both else ''}",
            label,
            edge=True,
            src=s,
            tgt=t,
            points=points,
        )

    def line(self, s, t, label=""):
        return self.add(
            f"endArrow=none;html=1;strokeColor={GREY};fontSize=10;labelBackgroundColor=#FFFFFF;",
            label,
            edge=True,
            src=s,
            tgt=t,
        )

    def text(self, label, x, y, w=300, h=24, size=11, bold=False, color="#212529", align="left"):
        return self.add(
            f"text;html=1;whiteSpace=wrap;align={align};verticalAlign=middle;fontSize={size};fontColor={color};"
            f"{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def legend(self, x, y):
        self.text("Legend", x, y, 120, 20, 12, True)
        for i, (c, t) in enumerate(
            [
                (OURS, "Built in this repo"),
                (EXT, "Outside system / user tool"),
                (DATA, "Data store / queue / cache"),
                (INFRA, "Hosting / CI / network"),
                (RED, "Failure path"),
            ]
        ):
            self.add(
                f"rounded=1;html=1;fillColor={FILL[c]};strokeColor={c};strokeWidth=1.5;", "", x, y + 26 + i * 22, 16, 14
            )
            self.text(t, x + 24, y + 21 + i * 22, 190, 22, 11)

    def table(self, title, fields, x, y, color=DATA, w=240):
        h = 26 + 16 * len(fields)
        cid = self.add(
            f"swimlane;fontStyle=1;startSize=26;fillColor={FILL.get(color, '#fff')};strokeColor={color};html=1;fontSize=12;",
            title,
            x,
            y,
            w,
            h,
        )
        self.add(
            "text;html=1;align=left;verticalAlign=top;spacingLeft=6;fontSize=10;whiteSpace=wrap;",
            "<br>".join(fields),
            0,
            26,
            w,
            h - 26,
            parent=cid,
        )
        return cid

    def az(self, path, label, x, y, size=50):
        return self.add(
            f"image;aspect=fixed;html=1;points=[];align=center;fontSize=11;image=img/lib/azure2/{path}.svg;"
            "verticalLabelPosition=bottom;verticalAlign=top;labelBackgroundColor=#FFFFFF;",
            label,
            x,
            y,
            size,
            size,
        )

    def phone(self, label, x, y, color=OURS):
        return self.add(
            f"shape=mxgraph.android.phone2;strokeWidth=2;html=1;fillColor={FILL[color]};strokeColor={color};"
            "verticalLabelPosition=bottom;verticalAlign=top;fontSize=11;whiteSpace=wrap;",
            label,
            x,
            y,
            50,
            90,
        )

    def state(self, label, x, y, color=OURS, w=150, h=50):
        return self.add(
            f"rounded=1;arcSize=30;html=1;whiteSpace=wrap;fillColor={FILL[color]};strokeColor={color};fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def dot(self, x, y):
        return self.add("ellipse;html=1;fillColor=#212529;strokeColor=none;", "", x, y, 20, 20)

    def xml(self):
        edges = [c for c in self.cells if 'edge="1"' in c]
        others = [c for c in self.cells if 'edge="1"' not in c]
        body = '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(edges + others)
        return (
            f'<diagram id="{self.key}" name="{escape(self.name)}"><mxGraphModel dx="{self.w}" dy="{self.h}" grid="1" gridSize="10" '
            f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.w}" '
            f'pageHeight="{self.h}" math="0" shadow="0"><root>{body}</root></mxGraphModel></diagram>'
        )


pages = []


def msg(p, xs, a, b, label, y, color="#212529"):
    p.add(
        f"endArrow=block;endFill=1;html=1;strokeColor={color};fontSize=10;labelBackgroundColor=#FFFFFF;verticalAlign=bottom;fontColor={color};",
        label,
        edge=True,
    )
    p.cells[-1] = p.cells[-1].replace(
        '<mxGeometry relative="1" as="geometry"></mxGeometry>',
        f'<mxGeometry relative="1" as="geometry"><mxPoint x="{xs[a]}" y="{y}" as="sourcePoint"/><mxPoint x="{xs[b]}" y="{y}" as="targetPoint"/></mxGeometry>'
        if a != b
        # A call to itself: a short loop to the right of the lifeline.
        else f'<mxGeometry relative="1" as="geometry"><mxPoint x="{xs[a]}" y="{y - 8}" as="sourcePoint"/><mxPoint x="{xs[a]}" y="{y + 8}" as="targetPoint"/>'
        f'<Array as="points"><mxPoint x="{xs[a] + 40}" y="{y - 8}"/><mxPoint x="{xs[a] + 40}" y="{y + 8}"/></Array></mxGeometry>',
    )


def lifelines(p, cols, top=90, gap=270, x0=60, height=780):
    xs = []
    for i, (n, c) in enumerate(cols):
        x = x0 + i * gap
        xs.append(x + 90)
        p.box(f"<b>{n}</b>", x, top, 180, 40, c)
        p.add(
            f"line;strokeWidth=1;direction=south;html=1;dashed=1;strokeColor={GREY};", "", x + 89, top + 40, 2, height
        )
    return xs



# 1 Context
p = Page("ctx", "1 System context", 1400, 620)
p.title("System context", "A two-region Linux fleet run by Ansible and a Rust control-plane agent")
users = p.person("Users", 80, 120)
dev = p.person("Developer", 80, 380)
oncall = p.person("On-call", 1150, 120)
sys_ = p.box("<b>Fleet</b><br>Miniflux on Ubuntu hosts,<br>two regions, PostgreSQL HA", 520, 220, 300, 110, OURS, size=13)
git = p.box("Git host<br>(signed push webhook)", 80, 520, 200, 60, EXT)
s3 = p.box("S3<br>(restic backups)", 1150, 420, 180, 60, EXT)
p.arrow(users, sys_, "HTTP via global entry")
p.arrow(dev, git, "git push")
p.arrow(git, sys_, "deploy webhook (HMAC)")
p.arrow(sys_, oncall, "pages (Alertmanager)")
p.arrow(sys_, s3, "nightly encrypted backups")
pages.append(p)

# 2 Containers
p = Page("cont", "2 Containers", 1800, 900)
p.title("Containers", "Region A serves, region B is a warm standby; the edge fails over on health")
edge = p.box("<b>Global entry</b><br>Traefik failover<br>(Route 53 in AWS)", 760, 100, 230, 80, EXT)
p.group("Region A (primary)", 40, 230, 760, 470, OURS)
agw = p.box("<b>a-gw</b> Traefik<br>file provider", 80, 290, 200, 70, OURS)
aapps = p.box("<b>a-app1, a-app2</b><br>Miniflux (systemd)<br>+ a-app3 spare", 80, 430, 200, 90, OURS)
apgb = p.box("<b>PgBouncer</b><br>session pool", 360, 430, 160, 70, OURS)
apg = p.db("a-db<br>PostgreSQL 16<br>primary", 580, 410, 160, 110)
p.group("Region B (standby)", 880, 230, 520, 470, OURS)
bgw = p.box("<b>b-gw</b> Traefik", 920, 290, 200, 70, OURS)
bapp = p.box("<b>b-app1</b> Miniflux", 920, 430, 200, 70, OURS)
bpgb = p.box("<b>PgBouncer</b>", 1170, 435, 160, 60, OURS)
bpg = p.db("b-db<br>hot standby<br>(read replica)", 1170, 540, 160, 100)
ops = p.box("<b>ops</b>: Prometheus, Alertmanager,<br>Grafana, <b>fleetd</b> (Rust)", 1460, 300, 300, 100, INFRA)
ctl = p.box("<b>ctl</b> Ansible control node<br>(prod control plane)", 1460, 480, 300, 70, INFRA)
s3 = p.box("S3 (RustFS in the lab)<br>restic repository", 1460, 620, 300, 60, EXT)
p.arrow(edge, agw, "primary")
p.arrow(edge, bgw, "fallback", dashed=True)
p.arrow(agw, aapps, "")
p.arrow(aapps, apgb, "")
p.arrow(apgb, apg, "")
p.arrow(bgw, bapp, "")
p.arrow(bapp, bpgb, "")
p.arrow(bpgb, bpg, "")
p.arrow(apg, bpg, "WAL streaming (slot)", color=DATA, points=[(660, 590)])
p.arrow(apg, s3, "restic nightly", color=DATA, points=[(660, 680), (1610, 680)])
p.arrow(ops, agw, "drain / undrain over SSH", dashed=True, points=[(1610, 260), (180, 260)])
pages.append(p)

# 3 Deployment
p = Page("dep", "3 Deployment", 1600, 700)
p.title("Deployment (AWS target)", "Two regions, peered VPCs; gateways public, everything else private; SSH only from the VPN")
for gx, region, hosts in ((40, "eu-west-1 (region A)", ["gw (public)", "app1", "app2", "app3 (spare)", "db r6i.large", "ops"]),
                          (820, "eu-central-1 (region B)", ["gw (public)", "app1", "db r6i.large", "S3 backups (object lock)"])):
    p.group(region, gx, 100, 720, 480, INFRA)
    for i, h in enumerate(hosts):
        p.box(h, gx + 40 + (i % 3) * 225, 170 + (i // 3) * 140, 200, 70, OURS if "S3" not in h else EXT)
p.box("Route 53 failover records<br>+ health checks", 600, 610, 400, 60, EXT)
pages.append(p)

# 4 Data flow
p = Page("df", "4 Data flow", 1800, 480)
p.title("Data flows: a write, and its copies")
prev = None
for i, (t, c) in enumerate([("User POST", EXT), ("Edge", EXT), ("a-gw", OURS), ("Miniflux", OURS), ("PgBouncer", OURS), ("a-db commit", OURS), ("WAL stream<br>to b-db", DATA), ("b-db replay<br>(read replica)", OURS)]):
    b = p.box(t, 20 + i * 220, 160, 190, 70, c)
    if prev:
        p.arrow(prev, b, "")
    prev = b
d1 = p.box("02:15 pg_dump -> restic<br>(encrypted, deduplicated)", 1120, 330, 260, 70, DATA)
d2 = p.box("S3 bucket", 1460, 330, 180, 70, EXT)
p.arrow(d1, d2, "")
pages.append(p)

# 5 Sequence
p = Page("seq", "5 Sequence", 1800, 900)
p.title("Sequence: a rolling deploy, with the failure path")
xs = lifelines(p, [("Git host", EXT), ("fleetd", OURS), ("Gateway", OURS), ("App host", OURS), ("Alertmanager", INFRA)], gap=320, height=760)
y = 160
for a, b, label in [(0, 1, "POST /webhook (HMAC, delivery id)"), (1, 0, "202 (409 if a deploy runs; dedupe repeats)"),
                    (1, 2, "rewrite backends without host (drain)"), (1, 3, "install release, restart (SSH)"),
                    (1, 3, "GET /healthcheck until 200"), (1, 2, "add host back"), (1, 1, "next host, next region")]:
    msg(p, xs, a, b, label, y)
    y += 50
y += 10
p.text("<b>Failure path</b>", 60, y, 300, 24, color=RED)
for a, b, label in [(3, 1, "health fails for 30 s"), (1, 3, "reinstall previous release"), (1, 2, "add host back"), (1, 4, "DeployRolledBack (page)"), (1, 1, "stop the rollout")]:
    y += 44
    msg(p, xs, a, b, label, y, RED)
pages.append(p)

# 6 Use cases
p = Page("uc", "6 Use cases", 1300, 600)
p.title("Use cases")
dev = p.person("Developer", 80, 150)
oc = p.person("On-call", 80, 400)
p.group("Fleet", 300, 90, 700, 480, OURS)
uc = {}
for i, (k, label) in enumerate([("deploy", "Deploy by git push"), ("rollback", "Roll back"), ("page", "Get paged"), ("failover", "Fail over a region"),
                                ("restore", "Restore a backup"), ("provision", "Provision a new host")]):
    uc[k] = p.add("ellipse;whiteSpace=wrap;html=1;fillColor=#E7F5FF;strokeColor=#1971C2;fontSize=12;", label, 380 + (i % 2) * 300, 130 + (i // 2) * 130, 240, 56)
for k in ("deploy", "rollback"):
    p.line(dev, uc[k])
for k in ("page", "failover", "restore", "provision"):
    p.line(oc, uc[k])
pages.append(p)

# 7 Modules
p = Page("mod", "7 Modules", 1500, 560)
p.title("Modules", "Ansible tiers in order, and the agent")
prev = None
for i, t in enumerate(["1 exporters", "2 database<br>primary, standby", "3 messaging<br>(empty slot)", "4 app<br>serial: 1", "5 gateway", "6 observability", "7 ops<br>backups, fleetd"]):
    b = p.box(t, 30 + i * 205, 130, 180, 70, OURS if i != 2 else GREY)
    if prev:
        p.arrow(prev, b, "")
    prev = b
m1 = p.box("fleetd/src/main.rs<br>HTTP, deploy, reconcile, autoscale", 200, 330, 320, 70, OURS)
m2 = p.box("fleetd/src/policy.rs<br>signatures, gateway file, scaling (tested)", 620, 330, 340, 70, OURS)
p.arrow(m1, m2, "")
pages.append(p)

# 8 Data model
p = Page("erd", "8 Data model", 1400, 560)
p.title("Data model", "Operational state (no app schema is ours: Miniflux owns its tables)")
p.table("fleetd state.json", ["current release {version, extra_env}", "previous release", "spare_active"], 60, 100)
p.table("host files", ["/etc/fleet-release", "/etc/miniflux.release.env", "/etc/traefik/dynamic/app.yml"], 460, 100, color=GREY)
p.table("metrics (textfile)", ["fleet_backup_last_success_timestamp_seconds", "fleet_restore_test_success", "fleet_restore_test_duration_seconds"], 860, 100, color=DATA)
p.table("restic repository", ["snapshots (tag nightly)", "retention 7 daily, 4 weekly, 6 monthly"], 460, 340, color=DATA)
pages.append(p)

# 9 State machines
p = Page("st", "9 State machines", 1500, 520)
p.title("State machines", "An app host during a deploy, and the database roles")
d = p.dot(40, 165)
s = {k: (p.state(lbl, 90 + i * 230, 150, c) if c else p.state(lbl, 90 + i * 230, 150)) for i, (k, lbl, c) in enumerate([("serving", "serving", DATA), ("drained", "drained", None), ("installing", "installing", None), ("checking", "health check", None)])}
p.arrow(d, s["serving"], "")
p.arrow(s["serving"], s["drained"], "deploy")
p.arrow(s["drained"], s["installing"], "2 s grace")
p.arrow(s["installing"], s["checking"], "")
p.arrow(s["checking"], s["serving"], "200: undrain", points=[(1055, 110), (165, 110)])
rb = p.state("rolled back + page", 1040, 150, RED)
p.arrow(s["checking"], rb, "30 s no 200")
z0 = p.dot(40, 385)
z1 = p.state("primary (A)", 90, 370, DATA)
z2 = p.state("standby streaming (B)", 380, 370)
z3 = p.state("B promoted", 700, 370, DATA)
z4 = p.state("A rebuilt as standby", 1000, 370)
p.arrow(z0, z1, "")
p.arrow(z1, z2, "pg_basebackup + slot")
p.arrow(z2, z3, "region A lost: pg_promote")
p.arrow(z3, z4, "failback: re-clone A")
pages.append(p)

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text('<mxfile host="generate_diagrams.py">' + "".join(pg.xml() for pg in pages) + "</mxfile>\n", encoding="utf-8")
print(f"{OUT}: {len(pages)} pages")
