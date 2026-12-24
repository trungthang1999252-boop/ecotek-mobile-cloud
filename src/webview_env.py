"""WebView2 DLL loader and shared environment constants via pythonnet."""

from __future__ import annotations

import os
import sys

try:
    import clr
except Exception:
    os.environ["PYTHONNET_RUNTIME"] = "coreclr"
    import clr

import webview

_WEBVIEW_LIB_DIR = os.path.join(os.path.dirname(webview.__file__), "lib")
if _WEBVIEW_LIB_DIR not in sys.path:
    sys.path.append(_WEBVIEW_LIB_DIR)

for _arch in ("win-x64", "win-arm64", "win-x86"):
    _native_dir = os.path.join(_WEBVIEW_LIB_DIR, "runtimes", _arch, "native")
    if os.path.isdir(_native_dir) and _native_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = _native_dir + ";" + os.environ.get("PATH", "")

clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")
clr.AddReference("System.Collections")
clr.AddReference("System.Threading")
clr.AddReference(os.path.join(_WEBVIEW_LIB_DIR, "Microsoft.Web.WebView2.Core.dll"))
clr.AddReference(os.path.join(_WEBVIEW_LIB_DIR, "Microsoft.Web.WebView2.WinForms.dll"))

import System.Windows.Forms as WinForms  # noqa: E402, F401
from Microsoft.Web.WebView2.Core import (  # noqa: E402, F401
    CoreWebView2,
    CoreWebView2CapturePreviewImageFormat,
    CoreWebView2Environment,
    CoreWebView2WebErrorStatus,
)
from Microsoft.Web.WebView2.WinForms import (  # noqa: E402, F401
    CoreWebView2CreationProperties,
    WebView2,
)
from System import Action, EventHandler, String, Uri  # noqa: E402, F401
from System.Drawing import (  # noqa: E402, F401
    Color,
    ContentAlignment,
    Font,
    FontStyle,
    Image as DrawingImage,
    Point,
    Rectangle,
    Size,
)
from System.IO import MemoryStream  # noqa: E402, F401
from System.Reflection import BindingFlags  # noqa: E402, F401
from System.Threading import ApartmentState, Thread, ThreadStart  # noqa: E402, F401
from System.Threading.Tasks import Task, TaskScheduler  # noqa: E402, F401
from System.Windows.Forms import Padding  # noqa: E402, F401

# MUST stay identical across every WebView2 sharing the same UserDataFolder.
SHARED_BROWSER_ARGS = "--disable-features=ElasticOverscroll"
SHARED_LANGUAGE = "vi-VN"


def create_creation_properties(
    profiles_root: str | os.PathLike[str],
    profile_name: str,
) -> CoreWebView2CreationProperties:
    """Create consistent CreationProperties isolating cookies/storage by ProfileName."""
    abs_root = os.path.abspath(str(profiles_root))
    os.makedirs(abs_root, exist_ok=True)

    props = CoreWebView2CreationProperties()
    props.UserDataFolder = abs_root
    props.ProfileName = profile_name
    props.Language = SHARED_LANGUAGE
    props.AdditionalBrowserArguments = SHARED_BROWSER_ARGS
    props.IsInPrivateModeEnabled = False
    return props


def set_double_buffered(control: WinForms.Control) -> None:
    """Enable DoubleBuffered on a WinForms control to minimize flicker."""
    try:
        prop = clr.GetClrType(WinForms.Control).GetProperty(
            "DoubleBuffered",
            BindingFlags.Instance | BindingFlags.NonPublic,
        )
        if prop is not None:
            prop.SetValue(control, True, None)
    except Exception:
        pass
