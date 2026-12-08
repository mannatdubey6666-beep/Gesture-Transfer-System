import cv2
import numpy as np
import time
import math

CYAN=(255,220,60)
MAGENTA=(255,70,220)
ELECTRIC_BLUE=(255,140,40)
NEON_GREEN=(80,255,130)
AMBER=(80,190,255)
DANGER_RED=(80,80,255)

def _glow(frame, layer, strength=0.35, blur=9):
    blurred=cv2.GaussianBlur(layer,(0,0),blur)
    cv2.addWeighted(frame,1.0,blurred,strength,0,frame)

def overlay_rect_glass(frame,x,y,w,h,accent=CYAN,alpha=0.16):
    overlay=frame.copy()
    cv2.rectangle(overlay,(x,y),(x+w,y+h),(18,24,40),-1)
    cv2.addWeighted(overlay,alpha,frame,1-alpha,0,frame)
    cv2.rectangle(frame,(x,y),(x+w,y+h),accent,1)

def draw_corner_brackets(frame,x,y,w,h,color=CYAN,size=16,thickness=2):
    for sx,sy in ((1,1),(-1,1),(1,-1),(-1,-1)):
        x0=x if sx==1 else x+w; y0=y if sy==1 else y+h
        cv2.line(frame,(x0,y0),(x0+sx*size,y0),color,thickness)
        cv2.line(frame,(x0,y0),(x0,y0+sy*size),color,thickness)

def glow_text(frame,text,pos,scale,color,thickness=1,glow=3):
    layer=np.zeros_like(frame)
    cv2.putText(layer,text,pos,cv2.FONT_HERSHEY_SIMPLEX,scale,color,thickness,cv2.LINE_AA)
    _glow(frame,layer,0.7,max(3,glow*2))
    cv2.putText(frame,text,pos,cv2.FONT_HERSHEY_SIMPLEX,scale,color,thickness,cv2.LINE_AA)

def draw_grid_overlay(frame,spacing=40,alpha=0.10):
    h,w=frame.shape[:2]
    layer=np.zeros_like(frame)
    for x in range(0,w,spacing): cv2.line(layer,(x,0),(x,h),(90,150,190),1)
    for y in range(0,h,spacing): cv2.line(layer,(0,y),(w,y),(90,150,190),1)
    cv2.addWeighted(layer,alpha,frame,1-alpha,0,frame)
    scan=int((time.time()*70)%max(h,1))
    cv2.line(frame,(0,scan),(w,scan),(120,220,255),1)

def draw_scanline(frame,y,color=CYAN): cv2.line(frame,(0,y),(frame.shape[1],y),color,1)

def draw_radial_progress(frame,center,radius,percent,color=NEON_GREEN):
    cv2.circle(frame,center,radius,(25,30,45),2,cv2.LINE_AA)
    end=-90+int(360*max(0,min(100,percent))/100)
    cv2.ellipse(frame,center,(radius,radius),0,-90,end,color,4,cv2.LINE_AA)
    txt=f"{int(percent)}%"
    tw,_=cv2.getTextSize(txt,cv2.FONT_HERSHEY_SIMPLEX,0.55,1)
    cv2.putText(frame,txt,(center[0]-tw[0]//2,center[1]+8),cv2.FONT_HERSHEY_SIMPLEX,0.55,color,1,cv2.LINE_AA)

def draw_hand_skeleton(frame,landmarks,width,height,line_color=CYAN,point_color=CYAN):
    connections=[(0,1),(1,2),(2,3),(3,4),(0,5),(5,6),(6,7),(7,8),(5,9),(9,10),(10,11),(11,12),(9,13),(13,14),(14,15),(15,16),(13,17),(17,18),(18,19),(19,20),(0,17)]
    pts=[(int(p.x*width),int(p.y*height)) for p in landmarks]
    layer=np.zeros_like(frame)
    for a,b in connections: cv2.line(layer,pts[a],pts[b],line_color,2,cv2.LINE_AA)
    _glow(frame,layer,0.7,7)
    for p in pts: cv2.circle(frame,p,4,point_color,-1,cv2.LINE_AA)

def draw_hud_panel(frame,x,y,w,h,title,rows,accent=CYAN):
    overlay_rect_glass(frame,x,y,w,h,accent,0.20)
    draw_corner_brackets(frame,x,y,w,h,accent,18,2)
    glow_text(frame,title,(x+18,y+30),0.58,accent,1,3)
    cv2.line(frame,(x+16,y+42),(x+w-16,y+42),accent,1)
    yy=y+68
    for text,color in rows:
        glow_text(frame,text,(x+18,yy),0.48,color,1,2)
        yy+=34
