"""Generate a structural PPTX test fixture. It is not a playable presentation."""

import argparse
from pathlib import Path
from xml.sax.saxutils import quoteattr
from zipfile import ZIP_DEFLATED, ZipFile


P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
MS = "http://schemas.microsoft.com/office/2007/relationships"
P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"

# Member numbers intentionally differ from presentation order.
SAMPLES = [
    (4, "开场片", "video", "../media/intro.mp4"),
    (2, "讲解", "audio", "media/demo%20voice.wav"),
    (6, "片尾配乐", "audio", "media/missing.wav"),
    (1, "外部片段", "video", "../shared/take.mp4"),
    (3, "原机素材", "video", "file:///D:/showcase/trailer.mp4"),
    (5, "线上演示", "video", "https://example.invalid/clip.mp4"),
]


def rel(key, kind, target, external=False):
    mode = ' TargetMode="External"' if external else ""
    return f'<Relationship Id="{key}" Type="{kind}" Target={quoteattr(target)}{mode}/>'


def rels(*entries):
    return f'<Relationships xmlns="{PKG}">{"".join(entries)}</Relationships>'


def write_demo(folder):
    folder.mkdir()
    (folder / "media").mkdir()
    (folder / "media" / "demo voice.wav").write_bytes(b"Demo placeholder")
    with ZipFile(folder / "show.pptx", "x", ZIP_DEFLATED) as z:
        types = ['<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
                 '<Default Extension="mp4" ContentType="video/mp4"/>',
                 '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>']
        z.writestr("_rels/.rels", rels(rel("rDoc", R + "/officeDocument", "ppt/presentation.xml")))
        ids, refs = [], []
        for n, name, kind, target in SAMPLES:
            part = f"slides/slide{n}.xml"
            types.append(f'<Override PartName="/ppt/{part}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')
            ids.append(f'<p:sldId id="{255+n}" r:id="r{n}"/>')
            refs.append(rel(f"r{n}", R + "/slide", part))
            external = n != 4
            links = [rel("rFile", R + "/" + kind, target, external)]
            extra = ""
            if not external:
                links.append(rel("rMedia", MS + "/media", target))
                extra = '<p:extLst><p:ext uri="demo"><p14:media r:embed="rMedia"/></p:ext></p:extLst>'
                z.writestr("ppt/media/intro.mp4", b"Demo placeholder")
            z.writestr("ppt/" + part, f"""<p:sld xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}" xmlns:p14="{P14}">
<p:cSld><p:spTree><p:pic><p:nvPicPr><p:cNvPr id="2" name={quoteattr(name)}/>
<p:cNvPicPr/><p:nvPr><a:{kind}File r:link="rFile"/>{extra}</p:nvPr>
</p:nvPicPr></p:pic></p:spTree></p:cSld></p:sld>""")
            z.writestr(f"ppt/slides/_rels/slide{n}.xml.rels", rels(*links))
        z.writestr("[Content_Types].xml", "".join(types) + "</Types>")
        z.writestr("ppt/presentation.xml",
                   f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>'
                   + "".join(ids) + "</p:sldIdLst></p:presentation>")
        z.writestr("ppt/_rels/presentation.xml.rels", rels(*refs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, metavar="NEW_DIRECTORY")
    args = parser.parse_args()
    try:
        write_demo(args.folder)
    except OSError:
        parser.error("Choose a new directory inside an existing local folder.")
    print("Created a synthetic test deck and placeholder media for structural checks only.")
