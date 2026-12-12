# Picture: what kind of climbing picture is this?

Use the Read tool to open the image file at `image_path` in the input below and look at
it. Then classify it. Do nothing else: no other files, no other tools.

## Kinds

- `topo_line`: a photo of rock with any drawn line, arrow, number or label marking a
  climbing route or its start, even thin, faint or small, even with a legend box or a
  caption over the photo. Look closely at crag photos for thin coloured or dotted lines.
- `topo_diagram`: a drawing of a route (hand sketch, scanned sketch, computer croquis), no
  photo of rock, even with text labels or a notes block.
- `guide_page`: a printed or scanned page or leaflet: paper with paragraphs of prose, a
  text column or a grade table beside a topo. A photo with a caption is not a page.
- `route_photo`: an unmarked photo where the climbing rock fills most of the frame, with
  or without a climber on it (even small); also close-ups of fixed gear, a belay or rock.
- `approach_photo`: landscape, path, parking, or the crag seen from afar with nobody on
  it; also a photo with a drawn approach path, descent or via ferrata line but no
  climbing route line.
- `people`: a person is the subject (portrait, group, walker, selfie) and the rock tells
  nothing about the route. A climber climbing is `route_photo`.
- `junk`: adverts, product shots, logos, watermark only, landscape with no crag.

## Legibility

3 = lines and text are clear at normal size; 2 = readable with effort (small, faint,
low resolution); 1 = cannot be read at working size. Use 3 for photos with nothing to read
that are sharp.

## Text

Copy any text visible in the picture as written (route names, grades, labels), pieces
separated by "; ". null when there is none. Do not translate.

## Printed credit

`printed_credit`: copy exactly as printed any credit that is part of the picture itself: a
copyright line, a watermark, a site name or address, a photographer's or author's name
(for example "© A. Name 2019", "www.example.com", "Foto: A. Name"). Several pieces are
separated by "; ". Copy only what you can read on the image. Do not use the caption, the
alt text or the file path, and never work out who owns the picture. null when no credit
is printed on it or you cannot read it.

## Input

```json
{{input}}
```

## Output

Reply with one JSON document only, valid against this schema:

```json
{{output_schema}}
```
