//! PNG encode and password-region blackout.

use crate::protocol::Element;

pub fn encode_png(width: u32, height: u32, rgb: &[u8]) -> Result<Vec<u8>, String> {
    let mut out = Vec::new();
    {
        let mut encoder = png::Encoder::new(&mut out, width, height);
        encoder.set_color(png::ColorType::Rgb);
        encoder.set_depth(png::BitDepth::Eight);
        let mut writer = encoder.write_header().map_err(|e| e.to_string())?;
        writer.write_image_data(rgb).map_err(|e| e.to_string())?;
    }
    Ok(out)
}

pub fn black_out(rgb: &mut [u8], width: i32, height: i32, elements: &[Element]) {
    for el in elements.iter().filter(|e| e.secure) {
        let x0 = el.x.max(0);
        let y0 = el.y.max(0);
        let x1 = (el.x + el.w).min(width);
        let y1 = (el.y + el.h).min(height);
        for y in y0..y1 {
            for x in x0..x1 {
                let i = ((y * width + x) * 3) as usize;
                if i + 2 < rgb.len() {
                    rgb[i] = 0;
                    rgb[i + 1] = 0;
                    rgb[i + 2] = 0;
                }
            }
        }
    }
}

pub fn fake_frame(width: i32, height: i32) -> (Vec<u8>, Vec<Element>) {
    let mut rgb = vec![32u8; (width * height * 3) as usize];
    for y in 0..height {
        for x in 0..width {
            let i = ((y * width + x) * 3) as usize;
            rgb[i] = 32;
            rgb[i + 1] = 36;
            rgb[i + 2] = 44;
        }
    }
    let elements = vec![
        Element {
            name: "Search".into(),
            role: "edit".into(),
            x: 40,
            y: 40,
            w: 240,
            h: 28,
            secure: false,
        },
        Element {
            name: "Password".into(),
            role: "password".into(),
            x: 40,
            y: 90,
            w: 240,
            h: 28,
            secure: true,
        },
    ];
    black_out(&mut rgb, width, height, &elements);
    (rgb, elements)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn password_region_is_black() {
        let (rgb, _) = fake_frame(80, 120);
        let i = ((90 * 80 + 40) * 3) as usize;
        assert_eq!(&rgb[i..i + 3], &[0, 0, 0]);
    }
}
