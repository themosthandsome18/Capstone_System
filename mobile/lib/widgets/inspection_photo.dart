part of '../main.dart';

/// The photo saved with a staff inspection ("Photo Documentation"). View only: nothing here adds,
/// replaces or removes a photo.
class InspectionPhotoSection extends StatelessWidget {
  const InspectionPhotoSection({super.key, required this.stored});

  /// The server's `photo_documentation`, never blank.
  final String stored;

  @override
  Widget build(BuildContext context) {
    final url = serverImageUrl(stored);
    return Card(
      key: const ValueKey('inspection-photo-section'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text('Photo Documentation', style: TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 10),
            if (url == null)
              const Text('A photo reference is recorded but cannot be displayed.')
            else
              _InspectionPhoto(
                key: ValueKey(url),
                url: url,
                height: 220,
                builder: (picture) => Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Semantics(
                      button: true,
                      label: 'Inspection photo. View full screen',
                      child: InkWell(
                        key: const ValueKey('inspection-photo-thumbnail'),
                        onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
                          fullscreenDialog: true,
                          builder: (_) => InspectionPhotoViewer(url: url),
                        )),
                        child: Container(
                          height: 220,
                          color: const Color(0xFFF1F4F3),
                          child: picture,
                        ),
                      ),
                    ),
                    const SizedBox(height: 6),
                    const Text('Tap the photo to view it full screen.', style: TextStyle(fontSize: 12)),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// One inspection photo on black, pinch to zoom. The Close button and the phone's Back leave it.
class InspectionPhotoViewer extends StatelessWidget {
  const InspectionPhotoViewer({super.key, required this.url});
  final String url;

  @override
  Widget build(BuildContext context) => Scaffold(
    key: const ValueKey('inspection-photo-viewer'),
    backgroundColor: Colors.black,
    body: Stack(
      fit: StackFit.expand,
      children: [
        InteractiveViewer(
          maxScale: 5,
          child: SizedBox.expand(
            child: _InspectionPhoto(url: url, color: Colors.white, builder: (picture) => picture),
          ),
        ),
        SafeArea(
          child: Align(
            alignment: Alignment.topLeft,
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: IconButton(
                key: const ValueKey('inspection-photo-viewer-close'),
                tooltip: 'Close',
                onPressed: () => Navigator.of(context).maybePop(),
                style: IconButton.styleFrom(backgroundColor: Colors.black54, foregroundColor: Colors.white),
                icon: const Icon(Icons.close),
              ),
            ),
          ),
        ),
      ],
    ),
  );
}

/// The picture with its waiting and failed states. [builder] wraps it only once it has arrived.
class _InspectionPhoto extends StatelessWidget {
  const _InspectionPhoto({super.key, required this.url, required this.builder, this.height, this.color});

  final String url;
  final Widget Function(Widget picture) builder;
  final double? height;
  final Color? color;

  /// A HEIC/HEIF file that arrived but this device cannot decode, as opposed to one that never came.
  bool _undecodableHeic(Object error) {
    final path = (Uri.tryParse(url)?.path ?? url).toLowerCase();
    if (!path.endsWith('.heic') && !path.endsWith('.heif')) return false;
    return !(error is NetworkImageLoadException ||
        error is SocketException ||
        error is HttpException ||
        error is TlsException ||
        error is http.ClientException ||
        error is TimeoutException);
  }

  @override
  Widget build(BuildContext context) => Image.network(
    url,
    fit: BoxFit.contain,
    semanticLabel: 'Inspection photo',
    frameBuilder: (context, child, frame, wasSynchronouslyLoaded) {
      if (frame == null && !wasSynchronouslyLoaded) {
        return SizedBox(height: height, child: Center(child: CircularProgressIndicator(color: color)));
      }
      return builder(child);
    },
    errorBuilder: (context, error, stackTrace) => Center(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.broken_image_outlined, color: color, size: 40),
            const SizedBox(height: 8),
            Text(
              _undecodableHeic(error) ? "Photo can't be shown on this device" : 'The photo could not be loaded.',
              textAlign: TextAlign.center,
              style: TextStyle(color: color),
            ),
          ],
        ),
      ),
    ),
  );
}
