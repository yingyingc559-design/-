from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files,collect_submodules,copy_metadata
import sys
root=Path(SPECPATH).parent
src=root/'src'
sys.path.insert(0,str(src))
datas=[(str(src/name/folder),name+'/'+folder) for name,folder in (
    ('ra_core','migrations'),('ra_ui','resources'),('research_atlas','assets'))]
for package in ('opencc','docx','certifi'):
    datas+=collect_data_files(package)
for package in ('pymupdf','networkx','opencc-python-reimplemented'):
    datas+=copy_metadata(package)
for folder in ('Templates','licenses'):
    if (root/folder).exists():
        datas.append((str(root/folder),'research_atlas/'+folder))
a=Analysis([str(src/'research_atlas'/'__main__.py')],pathex=[str(src)],datas=datas,
    hiddenimports=collect_submodules('ra_engine')+['PySide6.QtSvg','PySide6.QtPdf','PySide6.QtPrintSupport',
    'PySide6.QtTest','PIL.TiffImagePlugin','PIL.JpegImagePlugin','lxml._elementpath','openpyxl','pymupdf'],
    excludes=['pytest','pytestqt','tests','ra_ui.fakes','tkinter','PySide6.QtWebEngineCore','IPython'],
    hooksconfig={'qt':{'translations':['zh_CN','en']}})
# Multipage TIFF is decoded by Pillow. Do not ship a Qt plugin with a mismatched Linux libtiff ABI.
if sys.platform.startswith("linux"):
    a.binaries=[entry for entry in a.binaries if not entry[0].endswith("/libqtiff.so")]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='ResearchAtlas',debug=False,
    console=False,strip=False,upx=False,icon=str(root/'packaging'/'atlas.ico') if sys.platform=='win32' else None)
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='ResearchAtlas')
