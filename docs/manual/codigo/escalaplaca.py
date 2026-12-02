def plate_scale(tel: Telescope, cam: Camera, video_width: Optional[int] = None) -> float:
    """Escala de placa en ″/px."""
    return 206.265 * cam.effective_pixel_um(video_width) / tel.focal_mm
