from tkinter import *
import tkinter.messagebox as tkMessageBox
import socket, threading, sys, traceback, os
import time

from RtpPacket import RtpPacket

CACHE_FILE_NAME = "cache-"
CACHE_FILE_EXT = ".jpg"

class Client:
    INIT = 0
    READY = 1
    PLAYING = 2
    state = INIT
    
    SETUP = 0
    PLAY = 1
    PAUSE = 2
    TEARDOWN = 3
    
    # Initiation..
    def __init__(self, master, serveraddr, serverport, rtpport, filename):
        self.master = master
        self.master.protocol("WM_DELETE_WINDOW", self.handler)
        self.createWidgets()
        self.serverAddr = serveraddr
        self.serverPort = int(serverport)
        self.rtpPort = int(rtpport)
        self.fileName = filename
        self.rtspSeq = 0
        self.sessionId = 0
        self.requestSent = -1
        self.teardownAcked = 0
        self.connectToServer()
        self.frameNbr = 0
        
        # Statistics
        self.totalPacketsReceived = 0
        self.totalPacketsLost = 0
        self.totalDataReceived = 0
        self.startTime = 0
        self.endTime = 0
        
        # For FPS calculation
        self.lastFrameTime = 0
        self.currentFPS = 0
        
    def createWidgets(self):
        """Build GUI."""
        # Create Setup button
        self.setup = Button(self.master, width=20, padx=3, pady=3)
        self.setup["text"] = "Setup"
        self.setup["command"] = self.setupMovie
        self.setup.grid(row=1, column=0, padx=2, pady=2)
        
        # Create Play button        
        self.start = Button(self.master, width=20, padx=3, pady=3)
        self.start["text"] = "Play"
        self.start["command"] = self.playMovie
        self.start.grid(row=1, column=1, padx=2, pady=2)
        
        # Create Pause button            
        self.pause = Button(self.master, width=20, padx=3, pady=3)
        self.pause["text"] = "Pause"
        self.pause["command"] = self.pauseMovie
        self.pause.grid(row=1, column=2, padx=2, pady=2)
        
        # Create Teardown button
        self.teardown = Button(self.master, width=20, padx=3, pady=3)
        self.teardown["text"] = "Teardown"
        self.teardown["command"] = self.exitClient
        self.teardown.grid(row=1, column=3, padx=2, pady=2)
        
        # Create a label to display the movie
        self.label = Label(self.master, height=19)
        self.label.grid(row=0, column=0, columnspan=4, sticky=W+E+N+S, padx=5, pady=5) 
        
        # Add FPS display label
        self.fpsLabel = Label(self.master, text="FPS: 0.0", fg="blue")
        self.fpsLabel.grid(row=2, column=0, columnspan=4, pady=2)
    
    def setupMovie(self):
        """Setup button handler."""
        if self.state == self.INIT:
            print("Sending SETUP request for webcam stream")
            self.sendRtspRequest(self.SETUP)
    
    def exitClient(self):
        """Teardown button handler."""
        print("Sending TEARDOWN request")
        self.sendRtspRequest(self.TEARDOWN)
        self.displayStatistics()  # Display statistics before closing the GUI
        self.master.destroy()  # Close the GUI window
        
        # Delete cache file if it exists
        cache_file = CACHE_FILE_NAME + str(self.sessionId) + CACHE_FILE_EXT
        if os.path.exists(cache_file):
            os.remove(cache_file)

    def pauseMovie(self):
        """Pause button handler."""
        if self.state == self.PLAYING:
            print("Sending PAUSE request")
            self.sendRtspRequest(self.PAUSE)
    
    def playMovie(self):
        """Play button handler."""
        if self.state == self.READY:
            print("Sending PLAY request for webcam stream")
            # Create a new thread to listen for RTP packets
            threading.Thread(target=self.listenRtp).start()
            self.playEvent = threading.Event()
            self.playEvent.clear()
            self.sendRtspRequest(self.PLAY)
            self.startTime = time.time()
    
    def listenRtp(self):        
        """Listen for RTP packets."""
        while True:
            try:
                data = self.rtpSocket.recv(65535)  # Increased buffer for JPEG
                if data:
                    rtpPacket = RtpPacket()
                    rtpPacket.decode(data)
                    
                    currFrameNbr = rtpPacket.seqNum()
                    print(f"Current Seq Num: {currFrameNbr}")
                    
                    # Calculate FPS
                    current_time = time.time()
                    if self.lastFrameTime > 0:
                        frame_interval = current_time - self.lastFrameTime
                        if frame_interval > 0:
                            self.currentFPS = 1.0 / frame_interval
                            # Update FPS label in GUI thread
                            self.master.after(0, self.updateFPSDisplay)
                    self.lastFrameTime = current_time
                    
                    if currFrameNbr > self.frameNbr: # Discard the late packet
                        self.frameNbr = currFrameNbr
                        self.updateMovie(self.writeFrame(rtpPacket.getPayload()))
                        self.totalPacketsReceived += 1
                        self.totalDataReceived += len(data)
                    else:
                        self.totalPacketsLost += 1
                        print(f"Late packet received. Expected: >{self.frameNbr}, Got: {currFrameNbr}")
            except socket.timeout:
                continue  # Just a timeout, keep listening
            except Exception as e:
                # Stop listening upon requesting PAUSE or TEARDOWN
                if hasattr(self, 'playEvent') and self.playEvent.isSet(): 
                    break
                
                # Upon receiving ACK for TEARDOWN request,
                # close the RTP socket
                if self.teardownAcked == 1:
                    if hasattr(self, 'rtpSocket'):
                        try:
                            self.rtpSocket.shutdown(socket.SHUT_RDWR)
                        except:
                            pass
                        self.rtpSocket.close()
                    break
                    
    def updateFPSDisplay(self):
        """Update FPS display in GUI."""
        self.fpsLabel.config(text=f"FPS: {self.currentFPS:.1f}")
                    
    def writeFrame(self, data):
        """Write the received frame to a temp image file. Return the image file."""
        cachename = CACHE_FILE_NAME + str(self.sessionId) + CACHE_FILE_EXT
        try:
            with open(cachename, "wb") as file:
                file.write(data)
            return cachename
        except Exception as e:
            print(f"Error writing frame: {e}")
            return None
    
    def updateMovie(self, imageFile):
        """Update the image file as video frame in the GUI."""
        if not imageFile:
            return
            
        try:
            # Try to use PIL if available (better for JPEG)
            try:
                from PIL import Image, ImageTk
                photo = ImageTk.PhotoImage(Image.open(imageFile))
            except ImportError:
                # Fallback to tkinter's PhotoImage (may not work with JPEG)
                print("Warning: Install Pillow for better JPEG support: pip install pillow")
                photo = PhotoImage(file=imageFile)
            
            self.label.configure(image=photo)
            self.label.image = photo
            
        except Exception as e:
            print(f"Error displaying image: {e}")
        
    def connectToServer(self):
        """Connect to the Server. Start a new RTSP/TCP session."""
        self.rtspSocket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.rtspSocket.connect((self.serverAddr, self.serverPort))
            print("Connected to server")
        except Exception as e:
            tkMessageBox.showwarning('Connection Failed', f'Connection to \'{self.serverAddr}\' failed: {e}')
    
    def sendRtspRequest(self, requestCode):
        """Send RTSP request to the server."""    
        # Setup request
        if requestCode == self.SETUP and self.state == self.INIT:
            threading.Thread(target=self.recvRtspReply).start()
            # Update RTSP sequence number.
            self.rtspSeq += 1
            
            # Write the RTSP request to be sent.
            # Note: filename parameter is ignored by server for webcam
            request = f"SETUP {self.fileName} RTSP/1.0\nCSeq: {self.rtspSeq}\nTransport: RTP/UDP; client_port= {self.rtpPort}"
            
            # Keep track of the sent request.
            self.requestSent = self.SETUP
        
        # Play request
        elif requestCode == self.PLAY and self.state == self.READY:
            # Update RTSP sequence number.
            self.rtspSeq += 1
            
            # Write the RTSP request to be sent.
            request = f"PLAY {self.fileName} RTSP/1.0\nCSeq: {self.rtspSeq}\nSession: {self.sessionId}"
            
            # Keep track of the sent request.
            self.requestSent = self.PLAY
        
        # Pause request
        elif requestCode == self.PAUSE and self.state == self.PLAYING:
            # Update RTSP sequence number.
            self.rtspSeq += 1
            
            # Write the RTSP request to be sent.
            request = f"PAUSE {self.fileName} RTSP/1.0\nCSeq: {self.rtspSeq}\nSession: {self.sessionId}"
            
            # Keep track of the sent request.
            self.requestSent = self.PAUSE
            
        # Teardown request
        elif requestCode == self.TEARDOWN and not self.state == self.INIT:
            # Update RTSP sequence number.
            self.rtspSeq += 1
            
            # Write the RTSP request to be sent.
            request = f"TEARDOWN {self.fileName} RTSP/1.0\nCSeq: {self.rtspSeq}\nSession: {self.sessionId}"
            
            # Keep track of the sent request.
            self.requestSent = self.TEARDOWN
        else:
            return
        
        # Send the RTSP request using rtspSocket.
        try:
            self.rtspSocket.send(request.encode())
            print('\nData sent:\n' + request)
        except Exception as e:
            print(f"Error sending RTSP request: {e}")
    
    def recvRtspReply(self):
        """Receive RTSP reply from the server."""
        while True:
            try:
                reply = self.rtspSocket.recv(1024)
                
                if reply: 
                    self.parseRtspReply(reply.decode("utf-8"))
                
                # Close the RTSP socket upon requesting Teardown
                if self.requestSent == self.TEARDOWN:
                    try:
                        self.rtspSocket.shutdown(socket.SHUT_RDWR)
                    except:
                        pass
                    self.rtspSocket.close()
                    break
            except Exception as e:
                print(f"Error receiving RTSP reply: {e}")
                break
    
    def parseRtspReply(self, data):
        """Parse the RTSP reply from the server."""
        lines = data.split('\n')
        if len(lines) < 3:
            print(f"Malformed RTSP reply: {data}")
            return
            
        seqNum = int(lines[1].split(' ')[1])
        
        # Process only if the server reply's sequence number is the same as the request's
        if seqNum == self.rtspSeq:
            session = int(lines[2].split(' ')[1])
            # New RTSP session ID
            if self.sessionId == 0:
                self.sessionId = session
            
            # Process only if the session ID is the same
            if self.sessionId == session:
                if int(lines[0].split(' ')[1]) == 200: 
                    if self.requestSent == self.SETUP:
                        # Update RTSP state.
                        self.state = self.READY
                        print("SETUP successful, ready to PLAY")
                        
                        # Open RTP port.
                        self.openRtpPort() 
                    elif self.requestSent == self.PLAY:
                        self.state = self.PLAYING
                        print("PLAY successful, streaming started")
                    elif self.requestSent == self.PAUSE:
                        self.state = self.READY
                        print("PAUSE successful")
                        
                        # The play thread exits. A new thread is created on resume.
                        if hasattr(self, 'playEvent'):
                            self.playEvent.set()
                    elif self.requestSent == self.TEARDOWN:
                        self.state = self.INIT
                        print("TEARDOWN successful")
                        
                        # Flag the teardownAcked to close the socket.
                        self.teardownAcked = 1 
    
    def openRtpPort(self):
        """Open RTP socket binded to a specified port."""
        # Create a new datagram socket to receive RTP packets from the server
        self.rtpSocket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        
        # Set the timeout value of the socket to 0.5sec
        self.rtpSocket.settimeout(0.5)
        
        try:
            # Bind the socket to the address using the RTP port given by the client user
            self.rtpSocket.bind(('', self.rtpPort))
            print(f"RTP socket bound to port: {self.rtpPort}")
        except Exception as e:
            tkMessageBox.showwarning('Unable to Bind', f'Unable to bind PORT={self.rtpPort}: {e}')

    def handler(self):
        """Handler on explicitly closing the GUI window."""
        self.pauseMovie()
        if tkMessageBox.askokcancel("Quit?", "Are you sure you want to quit?"):
            self.exitClient()
        else: # When the user presses cancel, resume playing.
            self.playMovie()
    
    def displayStatistics(self):
        """Display session statistics."""
        self.endTime = time.time()
        duration = self.endTime - self.startTime
        if duration > 0:
            total_packets = self.totalPacketsReceived + self.totalPacketsLost
            if total_packets > 0:
                packetLossRate = (self.totalPacketsLost / total_packets) * 100
            else:
                packetLossRate = 0
            dataRate = self.totalDataReceived / duration
            avgFPS = self.totalPacketsReceived / duration if duration > 0 else 0
            
            print("\n=== Session Statistics ===")
            print(f"Session Duration: {duration:.2f} seconds")
            print(f"Total Frames Received: {self.totalPacketsReceived}")
            print(f"Total Frames Lost: {self.totalPacketsLost}")
            print(f"Packet Loss Rate: {packetLossRate:.2f}%")
            print(f"Average FPS: {avgFPS:.2f}")
            print(f"Data Rate: {dataRate:.2f} bytes/second ({dataRate/1024:.2f} KB/s)")
            print(f"Total Data Received: {self.totalDataReceived} bytes ({self.totalDataReceived/1024:.2f} KB)")
        else:
            print("No statistics available (session too short)")