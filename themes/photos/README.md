# Slideshow photos

The `photoframe` theme shows the images in this folder as a slideshow. A
sample image (`sample.jpg`) ships here so the theme works out of the box.

To use your own pictures, either drop them in here, or edit
`themes/photoframe.yaml` and point `folder:` at another directory, e.g.:

```yaml
  - type: slideshow
    folder: "~/Pictures/Frame"
```

Supported formats: JPG, PNG, WEBP, BMP, GIF.

## Feeding it from Google Photos

Google's Photos API no longer allows automated access to your whole library,
so the simplest reliable way to show Google Photos is to let Google sync them
to a local folder and point the slideshow there:

- **Google Drive for desktop** with "Google Photos" backup enabled, or
- the Google Photos web/app **download** of an album,

then set `folder:` to that synced/downloaded directory.
