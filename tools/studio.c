/* Small offline orthographic studio for measured illustrations.
   No libc, imported functions, external shaders, filesystem or network.
   Rebuild the distributed wasm with tools/build_studio.py. */
typedef unsigned char u8;
typedef unsigned int u32;
typedef struct { float x,y,z; } V;
typedef struct { V p,n; } Vertex;
typedef struct { Vertex a,b,c; float m,id; } Tri;
typedef struct { V color; float family,rough,metal,lo,height,surface,padding[3]; } Mat;
typedef struct { float z; V normal; u32 mat; float shade; } Pixel;
extern unsigned char __heap_base;
u32 start(void) { return ((u32)&__heap_base+15u)&~15u; }

static inline float min(float a,float b){return a<b?a:b;}
static inline float max(float a,float b){return a>b?a:b;}
static inline float sat(float a){return min(1.f,max(0.f,a));}
static inline float mix(float a,float b,float t){return a+(b-a)*t;}
static inline float sq(float x){return x*x;}
static inline float ramp(float x){x=sat(x);return x*x*(3-2*x);}
static inline float band(float x,float m,float w,float softness){
    return ramp((w+softness-__builtin_fabsf(x-m))/(2*softness));
}
static inline float peak(float x,float m,float w){
    float p=(x-m)/w;
    return 1.f/sq(1.f+p*p);
}
static inline V v(float x,float y,float z){return (V){x,y,z};}
static inline V white(float s){return v(s,s,s);}
static inline V add(V a,V b){return v(a.x+b.x,a.y+b.y,a.z+b.z);}
static inline V sub(V a,V b){return v(a.x-b.x,a.y-b.y,a.z-b.z);}
static inline V mul(V a,float k){return v(a.x*k,a.y*k,a.z*k);}
static inline V cross(V a,V b){return v(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x);}
static inline V lerp(V a,V b,float k){return add(mul(a,1-k),mul(b,k));}
static inline float dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
static inline V norm(V a){return mul(a,1.f/__builtin_sqrtf(max(1.e-20f,dot(a,a))));}
static inline float rand(u32 x){
    x^=x>>15; x*=0x2c1b3c6du; x^=x>>12; x*=0x297a2d39u; x^=x>>15;
    return (float)(x>>8)*.000000059604644775390625f;
}
static inline float noise(float x,float y){
    int i=__builtin_floorf(x),j=__builtin_floorf(y);
    float a=ramp(x-i),b=ramp(y-j);
    u32 k=(u32)i*0x94d049bbu+(u32)j*0xb5297a4du;
    return mix(mix(rand(k),rand(k+0x94d049bbu),a),
               mix(rand(k+0xb5297a4du),rand(k+0x94d049bbu+0xb5297a4du),a),b)-.5f;
}
static inline V light_space(V p,V u,V d,V l,float shift){
    return v(shift+dot(u,p),shift+dot(d,p),dot(l,p));
}

/* Both views rasterise the identical triangles. Pixel centres lie at half
   integers. The z buffer stores camera distance toward the viewer. */
static inline void raster(Tri *tris,int count,int w,int h,Pixel *pixels,
                          u8 *ids,float *shadow,V u,V d,V l){
    for(int i=0;i<count;i++){
        Tri *t=tris+i;
        V a=t->a.p,b=t->b.p,c=t->c.p;
        float offs=w*.5f;
        if(shadow){
            a=light_space(a,u,d,l,offs);
            b=light_space(b,u,d,l,offs);
            c=light_space(c,u,d,l,offs);
        } else {
            a.x+=offs; b.x+=offs; c.x+=offs;
            a.y+=h*.5f; b.y+=h*.5f; c.y+=h*.5f;
        }
        int x0=max(0,min(a.x,min(b.x,c.x)));
        int x1=min(w-1,max(a.x,max(b.x,c.x)));
        int y0=max(0,min(a.y,min(b.y,c.y)));
        int y1=min(h-1,max(a.y,max(b.y,c.y)));
        V ab=sub(b,a),ac=sub(c,a);
        float det=ab.x*ac.y-ab.y*ac.x;
        if(__builtin_fabsf(det)<1.e-8f) continue;
        float ib=ac.y/det,jb=-ac.x/det,ic=-ab.y/det,jc=ab.x/det;
        for(int y=y0;y<=y1;y++){
            float dy=y+.5f-a.y;
            for(int x=x0;x<=x1;x++){
                float dx=x+.5f-a.x;
                float q=ib*dx+jb*dy,r=ic*dx+jc*dy,s=1.f-q-r;
                if(min(q,min(r,s)) < -.000006f)continue;
                int k=w*y+x;
                float z=a.z+q*ab.z+r*ac.z;
                if(shadow){
                    if(z>shadow[k])shadow[k]=z;
                }else if(z>pixels[k].z){
                    V n=add(mul(t->a.n,s),add(mul(t->b.n,q),mul(t->c.n,r)));
                    pixels[k].normal=norm(n);
                    pixels[k].z=z;
                    pixels[k].mat=(u32)t->m;
                    ids[k]=(u8)t->id;
                }
            }
        }
    }
}

/* Stratified texture-space area light. Bias varies with the light angle
   to avoid self-shadow acne on curved and chamfered surfaces. */
static void illumination(Tri *tris,int count,Pixel *p,int w,int h,float *map,
                         int side,int samples,float scale,int mirror){
    float sx=1.f,sy=0.f;
    for(int s=0;s<samples;s++){
        float r=.58f*__builtin_sqrtf((s+.5f)/samples);
        V light=norm(v(-.46f+sx*r,-.76f,.48f+sy*r));
        if(mirror)light.x=-light.x;
        float t=sx*(-.7373689f)-sy*.6754903f;
        sy=sx*.6754903f+sy*(-.7373689f); sx=t;
        V a=norm(v(light.z,0,-light.x)),b=cross(light,a);
        a=mul(a,scale); b=mul(b,scale);
        for(int i=0;i<side*side;i++)map[i]=-1.e16f;
        raster(tris,count,side,side,0,0,map,a,b,light);
        for(int i=0;i<w*h;i++){
            if(p[i].z < -1.e15f)continue;
            float nl=dot(p[i].normal,light);
            if(nl<=.008f)continue;
            V t=light_space(v(i%w+.5f-w*.5f,i/w+.5f-h*.5f,p[i].z),a,b,light,side*.5f);
            int x=t.x,y=t.y;
            if(x<0||x>=side||y<0||y>=side)continue;
            float bias=.21f+.86f/(scale*max(.07f,nl));
            float occ=ramp((map[y*side+x]-t.z-bias)/(1.f+.75f*bias));
            p[i].shade+=nl*(1.f-occ)/samples;
        }
    }
}

/* Short-range horizon occlusion from the visible z buffer. The offset is
   rotated per pixel. Large depth discontinuities do not darken the backdrop. */
static inline float contact(const Pixel *p,int x,int y,int w,int h,float scale,float jitter){
    const Pixel *hit=p+y*w+x;
    V n=hit->normal;
    float u=.84f-jitter*.57f,v=__builtin_sqrtf(1.f-u*u),accum=0;
    for(int k=0;k<7;k++){
        float value=0,dist=max(1.35f,scale*(.0011f+.0008f*jitter));
        for(int j=0;j<5;j++,dist*=2.2f){
            int ax=x+.5f+u*dist,ay=y+.5f+v*dist;
            if(ax<0||ax>=w||ay<0||ay>=h)continue;
            V dif;
            dif.x=ax-x;dif.y=ay-y;dif.z=p[ay*w+ax].z-hit->z;
            float d2=dot(dif,dif);
            float facing=dot(n,dif)/__builtin_sqrtf(max(.01f,d2));
            value=max(value,(facing-.045f)*sat(1.f-d2/sq(scale*.093f)));
        }
        accum+=value;
        float temp=.62349f*u-.7818315f*v;v=.7818315f*u+.62349f*v;u=temp;
    }
    return min(.72f,accum*.17f);
}

static inline V shade(V pos,V n,Mat m,float key,float ao,float scale,
                      float es,float ec,float grain){
    V albedo=m.color;
    V r=sub(mul(n,2.f*n.z),v(0,0,1));
    float y=-pos.y*ec+pos.z*es;
    float nz=-n.y*ec+n.z*es;
    float u=pos.x/scale,vv=pos.y/scale;
    float h=sat((y-m.lo)/max(m.height,.01f));
    float edge=sq(sq(sat(1.f-n.z)));
    float fill=sat(dot(n,v(.78f,-.34f,.52f)));
    float rim=sat(dot(n,v(.90f,-.18f,-.38f)));
    float wrap=.65f+.12f*nz+.035f*n.z+.19f*key+.13f*fill+.21f*rim;
    float gloss=.02f+.26f*m.rough;
    float sx=r.x-.17f*u,sy=r.y-.28f*vv;
    float left=band(sx,-.64f,.14f,gloss*1.35f)*band(sy,-.26f,.51f,.28f);
    float right=band(sx,.83f,.095f,gloss)*band(sy,-.04f,.54f,.23f);
    float top=band(sy,-.87f,.082f,gloss)*band(sx,-.21f,.51f,.2f);
    float spec=(left*1.05f+.74f*right+.39f*top)*sat(.70f+.56f*r.z);
    float sparkle=sq(sat(dot(r,v(-.47f,-.64f,.607f))));
    sparkle=sq(sq(sparkle));
    float texture=grain-.5f;
    int family=(int)m.family;
    V col;
    if(family==2){
        /* A broad reflected softbox, narrow white cards and a black flag.
           Compensate for reflected field orientation at a horizontal shaft. */
        float angle=n.x-.13f*vv*n.y+.06f*u;
        float a=angle*(1.f-__builtin_fabsf(n.y)*.64f)+n.y*.86f;
        float soft=.026f+m.rough*.31f;
        float brushed=.024f*texture+.03f*noise(u*83.f,y*1.4f);
        float studio=.54f+.16f*nz+.19f*key+.135f*fill+.17f*rim
           +.27f*peak(a,-.48f,.25f)+.25f*band(a,-.21f,.075f,soft)
           -.225f*band(a,.16f,.12f,soft*1.4f)+.16f*band(a,.42f,.045f,soft)
           +.28f*peak(a,.69f,.23f)+.21f*edge+.06f*h+brushed;
        float reflection=.50f*peak(a,-.36f,.08f+soft)+.17f*peak(a,.55f,.08f)+.32f*spec;
        col=lerp(mul(albedo,studio),v(1,.997f,.98f),sat(reflection));
    }else if(family==4){
        float tex=texture*.086f+noise(u*780.f,(vv+.24f*pos.z/scale)*780.f)*.040f
                  +.011f*noise(u*310.f,y*.27f);
        /* Inner wall, rim and cut plane should read as one material with
           visibly different normals, even in a small printed figure. */
        float face=m.surface==4.f?.060f:(m.surface==2.f?.028f:0.f);
        float bounce=m.surface==1.f?.017f*sat(1.f-h):.0f;
        col=add(mul(albedo,wrap+.21f*key+.20f*nz+.063f*h),
                white(face+bounce+.71f*tex+.048f*spec+.076f*edge+.058f*sparkle+.042f*rim));
    }else if(family==5){
        /* Accumulated absorption through the section. Reflection strips
           are registered to the liquid axis, independent of camera framing.
           A neutral liquid stays neutral, with extra depth contrast. */
        float radius=max(1.f,m.padding[2]);
        float x=(pos.x-m.padding[0])/radius;
        float t=(pos.z*ec+pos.y*es-m.padding[1])/radius;
        float rad=__builtin_sqrtf(sq(x)+sq(t));
        float ax=sat((nz-.24f)*1.85f);
        float mx=max(albedo.x,max(albedo.y,albedo.z));
        V extinction=v(sat(7.f*(mx-albedo.x)),sat(7.f*(mx-albedo.y)),sat(7.f*(mx-albedo.z)));
        V lower=sub(mul(albedo,.695f),mul(extinction,.312f));
        V upper=lerp(albedo,v(.91f,.99f,1.f),.135f);
        V body=lerp(lower,upper,.05f+.95f*ramp(1.19f*h));
        float side=.902f+.064f*key+.065f*n.x+.018f*n.z;
        body=mul(body,side*(.941f+.059f*ramp(h*8.f)));
        body=lerp(body,white(.94f),.022f*peak(h,.986f,.042f));
        float ripple=noise(u*800.f,vv*2500.f);
        /* A feathered area reflection. No sharp bars that might be
           mistaken for a level mark, submerged wire or reference line. */
        float reflected=t+.058f*x-.11f*sq(x)+.0018f*ripple;
        float lightbar=peak(reflected,-.13f,.16f)*peak(x,-.54f,.31f)
                      +.48f*peak(reflected,.08f,.24f)*peak(x,.55f,.31f);
        float bloom=peak(reflected,-.10f,.4f)*(.6f+.4f*peak(x,-.3f,.65f));
        float wall=sat((rad-.78f)*4.4f);
        float high=.343f+.084f*fill+.102f*key+.119f*t-.18f*wall;
        V surface=lerp(albedo,v(.92f,.997f,1.f),sat(high));
        surface=mul(surface,1.f-.056f*wall+.014f*ripple);
        surface=lerp(surface,white(1.f),sat(.37f*lightbar+.082f*bloom+.12f*top
                    +.48f*edge+.18f*spec+.27f*peak(rad,.991f,.016f)));
        col=lerp(body,surface,ax);
        ao*=.44f;
    }else if(family==6){
        float tex=texture*.037f+noise(u*993.f,vv*993.f)*.052f+.028f*noise(u*123.f,vv*103.f);
        col=add(mul(albedo,wrap+.026f*h),white(tex+.015f*spec));
    }else if(family==7){
        col=lerp(mul(albedo,.56f+.30f*fill+.11f*h),v(.93f,1,1),
                 sat(.10f+.37f*spec+.26f*edge+.19f*top+.14f*nz+.23f*sparkle));
    }else if(family==8){
        col=lerp(albedo,white(.98f),.18f*sat(n.z-.36f));
    }else{
        float ceramic=family==3;
        float coat=family==1;
        float light=wrap+.03f*h+.014f*texture;
        if(ceramic)light=light*.73f+.309f+.027f*peak(n.x,-.46f,.38f);
        if(coat)light+=.105f*key+.060f*n.x+.065f*h-.064f*(1.f-n.z);
        float satin=coat?.158f:(ceramic?.26f:.047f);
        float shine=(.66f*spec+.67f*sparkle+.45f*edge+.65f*rim)*satin
                    +.022f*top+.018f*left;
        col=lerp(mul(albedo,light),v(.98f,.99f,1.f),sat(shine));
    }
    return mul(col,1.f-.61f*ao);
}

/* Eight subpixel depth samples only at silhouette / material boundaries.
   Centres keep the original object ID for scientific callouts. We recycle
   the camera normals for resolved sRGB and the light map for depth samples.
   Bounded batches never allocate from the host or grow for dense CAD. */
typedef struct {float z;u32 tag;} SubPixel;
static const float ax[8]={.5625f,.4375f,.8125f,.3125f,.1875f,.0625f,.6875f,.9375f};
static const float ay[8]={.3125f,.6875f,.5625f,.1875f,.8125f,.4375f,.9375f,.0625f};
static void edge_pass(Tri *tris,int count,int w,int h,Pixel *p,u8 *ids,
                      u8 *rgba,float *map,int capacity){
    int n=w*h;
    for(int i=0;i<n;i++){
        p[i].mat=ids[i]?p[i].mat+1:0;
        p[i].normal=v(rgba[4*i],rgba[4*i+1],rgba[4*i+2]);
        p[i].shade=-1;
    }
    SubPixel *samples=(SubPixel*)map;
    int first=w+1;
    while(first<n-w-1){
        int used=0,last=first;
        for(;last<n-w-1 && used<capacity;last++){
            int k=last;
            u32 m=p[k].mat;
            if(m==p[k-1].mat && m==p[k+1].mat && m==p[k-w].mat && m==p[k+w].mat)continue;
            p[k].shade=(float)used;
            for(int s=0;s<8;s++)samples[8*used+s]=(SubPixel){-1.e16f,0};
            used++;
        }
        if(used==0)break;
        int startRow=first/w,endRow=(last-1)/w;
        for(int i=0;i<count;i++){
            Tri *t=tris+i;
            V a=t->a.p,b=t->b.p,c=t->c.p;
            a.x+=w*.5f; b.x+=w*.5f; c.x+=w*.5f;
            a.y+=h*.5f; b.y+=h*.5f; c.y+=h*.5f;
            int x0=max(0,min(a.x,min(b.x,c.x))),x1=min(w-1,max(a.x,max(b.x,c.x)));
            int y0=max(startRow,min(a.y,min(b.y,c.y))),y1=min(endRow,max(a.y,max(b.y,c.y)));
            V ab=sub(b,a),ac=sub(c,a);
            float det=ab.x*ac.y-ab.y*ac.x;
            if(__builtin_fabsf(det)<1.e-8f)continue;
            float ib=ac.y/det,jb=-ac.x/det,ic=-ab.y/det,jc=ab.x/det;
            for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
                int k=w*y+x;
                if(k<first||k>=last||p[k].shade<0)continue;
                SubPixel *sp=samples+8*(int)p[k].shade;
                float q0=ib*(x-a.x)+jb*(y-a.y),r0=ic*(x-a.x)+jc*(y-a.y);
                for(int s=0;s<8;s++){
                    float q=q0+ib*ax[s]+jb*ay[s],r=r0+ic*ax[s]+jc*ay[s];
                    if(min(q,min(r,1.f-q-r))<-.000006f)continue;
                    float z=a.z+q*ab.z+r*ac.z;
                    if(z>sp[s].z)sp[s]=(SubPixel){z,(u32)t->m+1};
                }
            }
        }
        for(int k=first;k<last;k++){
            if(p[k].shade<0)continue;
            SubPixel *sp=samples+8*(int)p[k].shade;
            V sum=white(0);
            int covered=0;
            for(int s=0;s<8;s++){
                if(!sp[s].tag)continue;
                int best=k;
                if(sp[s].tag!=p[k].mat){
                    float bestD=10.f;
                    for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){
                        int j=k+x+y*w;
                        if(!p[j].mat)continue;
                        float d=sq(x+.5f-ax[s])+sq(y+.5f-ay[s])+(p[j].mat!=sp[s].tag?5.f:0.f);
                        if(d<bestD){bestD=d;best=j;}
                    }
                }
                sum=add(sum,p[best].normal);covered++;
            }
            if(covered){
                sum=mul(sum,1.f/covered);
                rgba[4*k]=(u8)(sum.x+.5f);
                rgba[4*k+1]=(u8)(sum.y+.5f);
                rgba[4*k+2]=(u8)(sum.z+.5f);
                float alpha=covered*31.875f+.5f;
                rgba[4*k+3]=(u8)(ids[k]?max(128,alpha):min(127,alpha));
            }
        }
        first=last;
    }
}

/* Layout is explicitly mirrored in studio_cpu.py. The image and the object
   mask are contiguous, followed by scratch buffers. No host allocation. */
int paint(int count,int w,int h,int side,int samples,float es,float ec,float bound,
          int mirror,float balance){
    if(count<1||count>220000||w<8||h<8||w>4096||h>4096||
       (mirror!=0 && mirror!=1)||!(balance>=-.5f && balance<=.5f)||
       w*h>10000000||side<64||side>3072||samples<1||samples>64)return 1;
    Tri *t=(Tri*)start();
    Mat *m=(Mat*)(t+count);
    u8 *rgba=(u8*)(m+512);
    int size=w*h;
    u8 *ids=rgba+4*size;
    Pixel *pixels=(Pixel*)(((u32)(ids+size)+15u)&~15u);
    float *map=(float*)(pixels+size);
    if((u32)(map+side*side)>__builtin_wasm_memory_size(0)*65536u)return 2;
    for(int k=0;k<size;k++){
        pixels[k].z=-1.e16f;pixels[k].shade=0;ids[k]=0;
    }
    raster(t,count,w,h,pixels,ids,0,white(0),white(0),white(0));
    illumination(t,count,pixels,w,h,map,side,samples,side*.985f/bound,mirror);
    for(int i=0;i<size;i++){
        if(ids[i]){
            Pixel p=pixels[i];
            if(p.mat>=512)return 3;
            int x=i%w,y=i/w;
            float grain=rand((u32)i+81093u);
            float scale=max(w,h);
            V pos=v(x+.5f-w*.5f,y+.5f-h*.5f,p.z);
            float ao=contact(pixels,x,y,w,h,scale,rand((u32)i+10003u));
            /* Reflect the light rig only. The camera pass, face identity and
               contact occlusion do not move. Keep liquid highlights registered
               to each vessel's projected axis when reflecting the softboxes. */
            V n=p.normal;
            Mat mat=m[p.mat];
            if(mirror){
                n.x=-n.x;
                pos.x=-pos.x;
                mat.padding[0]=-mat.padding[0];
            }
            V color=shade(pos,n,mat,p.shade,ao,scale,es,ec,grain);
            if(balance!=0.f && mat.family!=8.f)
                color=mul(color,1.f+balance*p.normal.x);
            rgba[4*i]=(u8)(sat(color.x)*255+.5f);
            rgba[4*i+1]=(u8)(sat(color.y)*255+.5f);
            rgba[4*i+2]=(u8)(sat(color.z)*255+.5f);
            rgba[4*i+3]=255;
        }else{
            ((u32*)rgba)[i]=0;
        }
    }
    if(samples>=5)
        edge_pass(t,count,w,h,pixels,ids,rgba,map,side*side/16);
    return 0;
}
