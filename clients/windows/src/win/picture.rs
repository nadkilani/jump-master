//! One file as a picture for a model: a page of a PDF, or a photo,
//! at most [`SIDE`] pixels on its longer side. Windows does the reading (its
//! PDF renderer and Imaging Component), in a process that does nothing else
//! and ends after it: `freefall-windows --picture PATH [PAGE]`, a JPEG on stdout.

use windows::Data::Pdf::{PdfDocument, PdfPageRenderOptions};
use windows::Storage::StorageFile;
use windows::Storage::Streams::{DataReader, InMemoryRandomAccessStream};
use windows::Win32::Foundation::GENERIC_READ;
use windows::Win32::Graphics::Imaging::{
    CLSID_WICImagingFactory, GUID_WICPixelFormat32bppBGRA, IWICBitmapFrameDecode, IWICImagingFactory,
    WICBitmapDitherTypeNone, WICBitmapInterpolationModeFant, WICBitmapPaletteTypeCustom, WICBitmapTransformOptions,
    WICBitmapTransformRotate0, WICBitmapTransformRotate90, WICBitmapTransformRotate180, WICBitmapTransformRotate270,
    WICDecodeMetadataCacheOnDemand,
};
use windows::Win32::System::Com::StructuredStorage::PROPVARIANT;
use windows::Win32::System::Com::{CLSCTX_INPROC_SERVER, CoCreateInstance};
use windows::core::{HSTRING, w};

use crate::frame::Bgra;
use crate::win::jpeg::Jpeg;

/// Enough to read a page of print; more only costs more.
pub const SIDE: u32 = 1400;

fn err(what: &str) -> impl Fn(windows::core::Error) -> String + '_ {
    move |e| format!("picture: {what}: {e}")
}

/// How to turn a photo upright, from what the camera wrote in it (EXIF).
/// HEIC is upright already when Windows has read it.
fn turn(path: &str, frame: &IWICBitmapFrameDecode) -> WICBitmapTransformOptions {
    let path = path.to_ascii_lowercase();
    if ![".jpg", ".jpeg", ".tif", ".tiff"].iter().any(|e| path.ends_with(e)) {
        return WICBitmapTransformRotate0;
    }
    let mut value = PROPVARIANT::default();
    // SAFETY: `value` outlives the call and frees itself.
    let read = unsafe {
        frame
            .GetMetadataQueryReader()
            .and_then(|r| r.GetMetadataByName(w!("System.Photo.Orientation"), &mut value))
    };
    match read.ok().and_then(|()| u16::try_from(&value).ok()) {
        Some(3) => WICBitmapTransformRotate180,
        Some(6) => WICBitmapTransformRotate90,
        Some(8) => WICBitmapTransformRotate270,
        _ => WICBitmapTransformRotate0,
    }
}

/// On white: a JPEG has no see-through parts, and black print on none would
/// come out black on black.
fn on_white(data: &mut [u8]) {
    for p in data.chunks_exact_mut(4) {
        let a = p[3] as u32;
        for c in &mut p[..3] {
            *c = ((*c as u32 * a + 255 * (255 - a)) / 255) as u8;
        }
        p[3] = 255;
    }
}

/// The longer side becomes `SIDE`, never more than `most` times the size.
fn fit(width: f64, height: f64, most: f64) -> (u32, u32) {
    let scale = (SIDE as f64 / width.max(height).max(1.0)).min(most);
    (
        ((width * scale).round() as u32).clamp(1, SIDE),
        ((height * scale).round() as u32).clamp(1, SIDE),
    )
}

/// Page `number` (from 0) of a PDF, or a photo, which is one page. None: it
/// has no such page. Call `win::init` first.
pub fn picture(path: &str, number: u32) -> Result<Option<Vec<u8>>, String> {
    let is_pdf = path.to_ascii_lowercase().ends_with(".pdf");
    let jpeg = Jpeg::new()?;
    let shown = if is_pdf {
        match page(path, number)? {
            Some(png) => jpeg.decode(&png)?,
            None => return Ok(None),
        }
    } else if number > 0 {
        return Ok(None);
    } else {
        photo(path)?
    };
    jpeg.encode(&shown).map(Some)
}

/// A page of a PDF, as Windows draws it (a PNG).
fn page(path: &str, number: u32) -> Result<Option<Vec<u8>>, String> {
    let file = StorageFile::GetFileFromPathAsync(&HSTRING::from(path))
        .and_then(|f| f.join())
        .map_err(err("open"))?;
    let document = PdfDocument::LoadFromFileAsync(&file)
        .and_then(|d| d.join())
        .map_err(err("read the PDF"))?;
    if number > 0 && number >= document.PageCount().map_err(err("count the pages"))? {
        return Ok(None);
    }
    let page = document.GetPage(number).map_err(err("page"))?;
    let size = page.Size().map_err(err("page size"))?;
    let (width, height) = fit(size.Width as f64, size.Height as f64, 4.0);
    let options = PdfPageRenderOptions::new().map_err(err("options"))?;
    options.SetDestinationWidth(width).map_err(err("width"))?;
    options.SetDestinationHeight(height).map_err(err("height"))?;
    let stream = InMemoryRandomAccessStream::new().map_err(err("stream"))?;
    page.RenderWithOptionsToStreamAsync(&stream, &options)
        .and_then(|r| r.join())
        .map_err(err("draw"))?;
    let len = u32::try_from(stream.Size().map_err(err("size"))?).map_err(|_| "picture: too large")?;
    let reader = stream
        .GetInputStreamAt(0)
        .and_then(|input| DataReader::CreateDataReader(&input))
        .map_err(err("reader"))?;
    let read = reader.LoadAsync(len).and_then(|r| r.join()).map_err(err("load"))?;
    let mut out = vec![0u8; read as usize];
    reader.ReadBytes(&mut out).map_err(err("bytes"))?;
    Ok(Some(out))
}

fn photo(path: &str) -> Result<Bgra, String> {
    // SAFETY: every pointer is valid for its call, `data` is sized for the
    // rows that are copied, and COM objects are released when they drop.
    unsafe {
        let factory: IWICImagingFactory =
            CoCreateInstance(&CLSID_WICImagingFactory, None, CLSCTX_INPROC_SERVER).map_err(err("factory"))?;
        let frame = factory
            .CreateDecoderFromFilename(&HSTRING::from(path), None, GENERIC_READ, WICDecodeMetadataCacheOnDemand)
            .and_then(|d| d.GetFrame(0))
            .map_err(err("read the photo"))?;
        let (mut width, mut height) = (0u32, 0u32);
        frame.GetSize(&mut width, &mut height).map_err(err("photo size"))?;
        (width, height) = fit(width as f64, height as f64, 1.0);
        let scaler = factory.CreateBitmapScaler().map_err(err("scaler"))?;
        scaler
            .Initialize(&frame, width, height, WICBitmapInterpolationModeFant)
            .map_err(err("scale"))?;
        let converter = factory.CreateFormatConverter().map_err(err("converter"))?;
        converter
            .Initialize(
                &scaler,
                &GUID_WICPixelFormat32bppBGRA,
                WICBitmapDitherTypeNone,
                None,
                0.0,
                WICBitmapPaletteTypeCustom,
            )
            .map_err(err("convert"))?;
        let turned = factory.CreateBitmapFlipRotator().map_err(err("turn"))?;
        turned.Initialize(&converter, turn(path, &frame)).map_err(err("turn"))?;
        turned.GetSize(&mut width, &mut height).map_err(err("turned size"))?;
        let mut data = vec![0u8; width as usize * height as usize * 4];
        turned
            .CopyPixels(std::ptr::null(), width * 4, &mut data)
            .map_err(err("copy"))?;
        on_white(&mut data);
        Ok(Bgra { width, height, data })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A one-page PDF, 200 by 100 points, black on its left half.
    fn pdf() -> Vec<u8> {
        let objects = [
            "<</Type/Catalog/Pages 2 0 R>>".to_string(),
            "<</Type/Pages/Kids[3 0 R]/Count 1>>".to_string(),
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 100]/Contents 4 0 R/Resources<<>>>>".to_string(),
            "<</Length 20>>stream\n0 g 0 0 100 100 re f\nendstream".to_string(),
        ];
        let mut out = b"%PDF-1.4\n".to_vec();
        let mut at = Vec::new();
        for (i, body) in objects.iter().enumerate() {
            at.push(out.len());
            out.extend(format!("{} 0 obj\n{body}\nendobj\n", i + 1).bytes());
        }
        let start = out.len();
        out.extend(b"xref\n0 5\n0000000000 65535 f \n");
        for offset in at {
            out.extend(format!("{offset:010} 00000 n \n").bytes());
        }
        out.extend(format!("trailer\n<</Size 5/Root 1 0 R>>\nstartxref\n{start}\n%%EOF\n").bytes());
        out
    }

    #[test]
    fn what_is_see_through_is_white() {
        let mut data = vec![0, 0, 0, 0, 0, 0, 0, 255, 10, 20, 30, 255];
        on_white(&mut data);
        assert_eq!(data, [255, 255, 255, 255, 0, 0, 0, 255, 10, 20, 30, 255]);
    }

    #[test]
    fn a_pdf_and_a_photo_become_a_jpeg_that_fits() {
        crate::win::init().unwrap();
        let folder = std::env::temp_dir().join(format!("jm-picture-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let jpeg = Jpeg::new().unwrap();
        let dark = |img: &Bgra, x: u32| img.data[((img.height / 2 * img.width + x) * 4) as usize] < 60;

        let path = folder.join("Übersicht 1.pdf");
        std::fs::write(&path, pdf()).unwrap();
        let first = |path: &std::path::Path| jpeg.decode(&picture(path.to_str().unwrap(), 0).unwrap().unwrap()).unwrap();
        let shown = first(&path);
        assert_eq!(picture(path.to_str().unwrap(), 1).unwrap(), None, "it has one page");
        assert!(
            shown.width.abs_diff(2 * shown.height) <= 1 && (600..=SIDE).contains(&shown.width),
            "{} wide",
            shown.width
        );
        assert!(dark(&shown, shown.width / 8) && !dark(&shown, shown.width * 7 / 8));

        let big = Bgra {
            width: 2800,
            height: 700,
            data: vec![0; 2800 * 700 * 4],
        };
        let path = folder.join("photo.jpg");
        std::fs::write(&path, jpeg.encode(&big).unwrap()).unwrap();
        let shown = first(&path);
        assert_eq!((shown.width, shown.height), (1400, 350));
        assert_eq!(picture(path.to_str().unwrap(), 1).unwrap(), None);

        // The same photo as a phone that was held upright writes it: EXIF says to turn it by 90 degrees.
        let mut upright = std::fs::read(&path).unwrap();
        let exif: &[u8] = &[
            0xFF, 0xE1, 0, 34, b'E', b'x', b'i', b'f', 0, 0, b'M', b'M', 0, 42, 0, 0, 0, 8, 0, 1, 1, 0x12, 0, 3, 0, 0,
            0, 1, 0, 6, 0, 0, 0, 0, 0, 0,
        ];
        upright.splice(2..2, exif.iter().copied());
        let path = folder.join("upright.jpg");
        std::fs::write(&path, upright).unwrap();
        let shown = first(&path);
        assert_eq!((shown.width, shown.height), (350, 1400));

        for bad in ["broken.pdf", "broken.jpg"] {
            let path = folder.join(bad);
            std::fs::write(&path, b"no such thing").unwrap();
            assert!(picture(path.to_str().unwrap(), 0).is_err());
        }
        std::fs::remove_dir_all(&folder).unwrap();
    }
}
