import cv2
import time

class VideoStream:
    def __init__(self, camera_index=0):
        self.camera_index = camera_index
        self.cap = cv2.VideoCapture(camera_index)
        if not self.cap.isOpened():
            raise IOError(f"Cannot open camera {camera_index}")
        
        # Set camera properties
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        
        self.frameNum = 0
        
    def nextFrame(self):
        """Get next frame from webcam."""
        ret, frame = self.cap.read()
        if not ret:
            return None
        
        # Convert to JPEG
        ret, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ret:
            return None
        
        self.frameNum += 1
        return jpeg.tobytes()
        
    def frameNbr(self):
        """Get frame number."""
        return self.frameNum
    
    def release(self):
        """Release camera."""
        if self.cap:
            self.cap.release()