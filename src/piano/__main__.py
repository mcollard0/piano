"""Launch the offline Qt Quick application."""
import argparse;
from datetime import datetime, timezone;
import faulthandler;
from pathlib import Path;
import sys;
import threading;

from PySide6.QtCore import QTimer, QUrl, QObject, QEvent, qInstallMessageHandler;
from PySide6.QtGui import QPalette, QColor, QIcon;
from PySide6.QtWidgets import QApplication;
from PySide6.QtQml import QQmlApplicationEngine;
from PySide6.QtQuickControls2 import QQuickStyle;

from .controller import Controller;
from .pdf import PdfImages;


def log( text ):
    print( f"{datetime.now( timezone.utc ).isoformat( timespec='milliseconds' )} {text}", flush=True );


def install_diagnostics():
    faulthandler.enable( file=sys.stderr, all_threads=True );
    def qt_message( mode, context, message ):
        location = f" {context.file}:{context.line}" if context.file else "";
        log( f"QT {mode.name}{location}: {message}" );
    def thread_exception( args ):
        log( f"THREAD EXCEPTION {args.thread.name if args.thread else '?'}: {args.exc_type.__name__}: {args.exc_value}" );
        sys.__excepthook__( args.exc_type, args.exc_value, args.exc_traceback );
    def main_exception( exc_type, exc_value, exc_traceback ):
        log( f"UNCAUGHT EXCEPTION: {exc_type.__name__}: {exc_value}" );
        sys.__excepthook__( exc_type, exc_value, exc_traceback );
    qInstallMessageHandler( qt_message );
    threading.excepthook = thread_exception;
    sys.excepthook = main_exception;
    log( "DIAGNOSTIC enabled: Qt messages, uncaught exceptions and native fault stacks are reported." );


def main():
    parser = argparse.ArgumentParser();
    parser.add_argument( "--smoke", action="store_true", help="Load the GUI then exit after five seconds." );
    parser.add_argument( "--screenshot", help="Save a Qt window capture before smoke-test exit." );
    parser.add_argument( "--ble", action="store_true", help="Connect the verified GZUT-MIDI input on launch." );
    parser.add_argument( "--diagnostic", action="store_true", help="Log status, Qt lifecycle and fault diagnostics." );
    args = parser.parse_args();
    if args.diagnostic:
        install_diagnostics();
    QQuickStyle.setStyle( "Basic" );
    app = QApplication( sys.argv[ :1 ] );
    app.setApplicationName( "Piano Tutor" );
    app.setDesktopFileName( "piano-tutor" );
    icon_path = Path( __file__ ).resolve().parents[ 2 ] / "assets/visuals/piano-icon.svg";
    app_icon = QIcon( str( icon_path ) ) if icon_path.is_file() else QIcon();
    if not app_icon.isNull():
        app.setWindowIcon( app_icon );
    palette = QPalette();
    for role, color in ( ( QPalette.Window, "#151921" ), ( QPalette.WindowText, "#e7ecf2" ), ( QPalette.Base, "#171d27" ), ( QPalette.Text, "#e7ecf2" ), ( QPalette.Button, "#272f3e" ), ( QPalette.ButtonText, "#e7ecf2" ), ( QPalette.Highlight, "#bb3f65" ), ( QPalette.HighlightedText, "#ffffff" ) ):
        palette.setColor( role, QColor( color ) );
    app.setPalette( palette );
    controller = Controller();
    controller.inputs.diagnostic = args.diagnostic;
    if args.diagnostic:
        last_status = [ None ];
        def report_status():
            status = ( controller.state.get( "inputStatus" ), controller.state.get( "connected" ) );
            if status != last_status[ 0 ]:
                last_status[ 0 ] = status;
                log( f"APP status={status[ 0 ]!r} connected={status[ 1 ]}" );
        controller.changed.connect( report_status );
        app.aboutToQuit.connect( lambda: log( "APP aboutToQuit emitted" ) );
        app.lastWindowClosed.connect( lambda: log( "APP last window closed" ) );
    engine = QQmlApplicationEngine();
    engine.addImageProvider( "sheet", PdfImages() );
    engine.rootContext().setContextProperty( "tutor", controller );
    engine.load( QUrl.fromLocalFile( str( Path( __file__ ).parent / "qml/Main.qml" ) ) );
    if not engine.rootObjects():
        if args.diagnostic:
            log( "APP QML root failed to load" );
        controller.close();
        return 1;
    window = engine.rootObjects()[ 0 ];
    if not app_icon.isNull():
        window.setIcon( app_icon );
    if args.diagnostic:
        class ExitEvents( QObject ):
            def eventFilter( self, watched, event ):
                if event.type() in ( QEvent.Type.Close, QEvent.Type.Quit ) and ( watched is window or watched is app ):
                    log( f"APP event={event.type().name} spontaneous={event.spontaneous()} accepted={event.isAccepted()}" );
                return False;
        exit_events = ExitEvents( app );
        app.installEventFilter( exit_events );
    app.aboutToQuit.connect( controller.close );
    if args.ble:
        QTimer.singleShot( 1200, lambda: controller.connectInput( "BLE" ) );
    elif not args.smoke:
        QTimer.singleShot( 1200, controller.autoConnectLastInput );
    if args.smoke:
        def finish():
            print( f"GUI smoke: loaded={controller.state.get( 'loaded' )}, notes={len( controller.notes )}, input={controller.state.get( 'inputStatus' )}", flush=True );
            if args.screenshot:
                filename = Path( args.screenshot );
                filename.parent.mkdir( parents=True, exist_ok=True );
                print( f"Screenshot saved: {engine.rootObjects()[ 0 ].grabWindow().save( str( filename ) )}", flush=True );
            app.exit( 0 if controller.state.get( "loaded" ) else 1 );
        QTimer.singleShot( 5000, finish );
    if args.diagnostic:
        log( "APP event loop starting" );
    result = app.exec();
    engine.deleteLater();
    app.sendPostedEvents( engine, QEvent.Type.DeferredDelete );
    if args.diagnostic:
        log( f"APP event loop returned {result}" );
    return result;


if __name__ == "__main__":
    sys.exit( main() );
