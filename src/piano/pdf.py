"""Local PDF reference images with true RGB inversion and bounded rendering."""
from collections import OrderedDict;
from pathlib import Path;
from urllib.parse import unquote;

from PySide6.QtCore import QSize, QUrl;
from PySide6.QtGui import QImage;
from PySide6.QtPdf import QPdfDocument;
from PySide6.QtQuick import QQuickImageProvider;


class PdfImages( QQuickImageProvider ):
    def __init__( self ):
        super().__init__( QQuickImageProvider.Image );
        self.cache = OrderedDict();

    def requestImage( self, identifier, size, requestedSize ):
        encoded, page, inverse = identifier.rsplit( "/", 2 );
        filename = QUrl( unquote( encoded ) ).toLocalFile();
        try:
            path = Path( filename );
            if path.stat().st_size > 20_000_000:
                raise ValueError( "PDF exceeds 20 MB." );
            key = ( filename, path.stat().st_mtime_ns, int( page ), inverse );
            if key in self.cache:
                image = self.cache.pop( key );
                self.cache[ key ] = image;
            else:
                document = QPdfDocument();
                if document.load( filename ) != QPdfDocument.Error.None_ or not 0 <= int( page ) < document.pageCount():
                    raise ValueError( "PDF could not be opened or page is unavailable." );
                points = document.pagePointSize( int( page ) );
                image = document.render( int( page ), QSize( 1600, min( 4000, round( 1600 * points.height() / points.width() ) ) ) );
                if inverse == "1":
                    image.invertPixels( QImage.InvertRgb );
                self.cache[ key ] = image;
                while len( self.cache ) > 4:
                    self.cache.popitem( last=False );
                document.close();
        except Exception as error:
            print( f"PDF reference: {error}", flush=True );
            image = QImage();
        if size is not None:
            size.setWidth( image.width() );
            size.setHeight( image.height() );
        return image;
