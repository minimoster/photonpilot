"""L1 open numerical EIM / finite-difference eigenmodes and steady heat.

Scalar guided-mode approximation, not vectorial FDE or a calibrated PDK.
Si Sellmeier: Frey, Leviton, Madison (2006), Table 5 at 295 K,
https://arxiv.org/abs/physics/0606168 .
Silica: Malitson (1965), https://doi.org/10.1364/JOSA.55.001205 .
"""
from __future__ import annotations
from functools import lru_cache
import math
from ..science import validate_spec,power_point,summarize

class DependencyMissing(RuntimeError): pass
def deps():
    try:
        import numpy as np
        import scipy.sparse as sp
        import scipy.sparse.linalg as sl
    except ImportError as e:
        raise DependencyMissing("dependency_missing: install numpy and scipy in the physics environment") from e
    return np,sp,sl

def material_indices(wl):
    if not 1.1<=wl<=3.71:raise ValueError("Sellmeier model validated range 1.1–3.71 um")
    t=295.; powers=[t**j for j in range(5)]
    cols=zip((10.4907,-1346.61,4.42827e7,.299713,-3517.10,1.71400e6),
             (-2.08020e-4,29.1664,-1.76213e6,-1.14234e-5,42.3892,-1.44984e5),
             (4.21694e-6,-.278724,-7.61575e4,1.67134e-7,-.357957,-6907.44),
             (-5.82298e-9,.00105939,678.414,-2.51049e-10,.00117504,-39.3699),
             (3.44688e-12,-1.35089e-6,103.243,2.32484e-14,-1.13212e-6,23.5770))
    v=[math.fsum(a*b for a,b in zip(c,powers)) for c in cols]
    l2=wl*wl
    si=math.sqrt(1+sum(v[i]*l2/(l2-v[i+3]**2) for i in range(3)))
    ox=math.sqrt(1+sum(a*l2/(l2-b*b) for a,b in [(0.6961663,.0684043),(.4079426,.1162414),(.8974794,9.896161)]))
    return si,ox

@lru_cache(maxsize=4096)
def solve_modes(width,wl,dx=.035,extent=4.):
    np,sp,sl=deps()
    if not .1<=width<=6 or not .01<=dx<=.07:raise ValueError("unsupported EIM width or mesh")
    si,ox=material_indices(wl);k=2*math.pi/wl
    # Symmetric 220 nm TE slab dispersion; EIM then solves transverse x eigenmodes.
    V=k*.11*math.sqrt(si*si-ox*ox);lo=0.;hi=min(V,math.pi/2-1e-10)
    for _ in range(64):
        u=(lo+hi)/2
        if u*math.tan(u)>math.sqrt(max(0,V*V-u*u)):hi=u
        else:lo=u
    nvert=math.sqrt(si*si-(((lo+hi)/2)/(.11*k))**2)
    x=np.arange(-extent+dx,extent,dx)
    # Center the grid for parity, integrate material filling per cell to retain nm changes.
    x=x-x.mean()
    fraction=np.maximum(0,np.minimum(x+dx/2,width/2)-np.maximum(x-dx/2,-width/2))/dx
    n2=ox**2+fraction*(nvert*nvert-ox*ox)
    n=len(x);A=sp.diags((np.ones(n-1)/dx**2,-2*np.ones(n)/dx**2+k*k*n2,np.ones(n-1)/dx**2),(-1,0,1),format="csc")
    # Hermitian finite difference eigenproblem: eigsh shift-invert, not a commercial solver.
    eig,vec=sl.eigsh(A,k=3,sigma=k*k*nvert*nvert,which="LM",v0=np.linspace(.2,1.,n),tol=1e-11)
    order=np.argsort(eig)[::-1];eig=eig[order];vec=vec[:,order]
    res=[float(np.linalg.norm(A@vec[:,i]-eig[i]*vec[:,i])/np.linalg.norm(vec[:,i])) for i in range(2)]
    neff0=float(math.sqrt(eig[0])/k)
    neff1=float(math.sqrt(eig[1])/k) if eig[1]>(ox*k)**2 and float(vec[:,1]@vec[::-1,1])<-.8 else None
    if neff0<=ox:raise ValueError("no guided fundamental in EIM")
    return neff0,neff1,max(res),vec[:,0],vec[:,1]

@lru_cache(maxsize=256)
def thermal(
    width,
    length,
    pitch=8.,
    step=.25,
    trench_width=0.,
    heater_width=3.,
    cladding_thickness=1.,
    trench_depth=3.4,
    ambient_k=300.,
    heater_power_mw=None,
    dn_dt=1.86e-4,
    return_field=False,
):
    np,sp,sl=deps()
    if not .1<=width<=6 or not 1<=length<=10000 or not pitch>max(width,3):raise ValueError("invalid thermal geometry")
    if not .05<=step<=.5:raise ValueError("unsupported thermal mesh")
    if not 0.<=trench_width<=12. or not .3<=heater_width<=12. or not .1<=cladding_thickness<=4.:
        raise ValueError("invalid heater or trench geometry")
    # Cell-centred finite volume: bottom y=-4 um at T=0, top/side
    # adiabatic (no face flux). Source integrates to 1 W/m of heater.
    margin=6.+max(0.,trench_width)
    y_top=max(2.,cladding_thickness+1.)
    nx=math.ceil((pitch+2*margin)/step);ny=math.ceil((y_top+4.)/step)
    dx=(pitch+2*margin)/nx;dy=(y_top+4.)/ny
    xs=-pitch/2-margin+(np.arange(nx)+.5)*dx
    ys=-4+(np.arange(ny)+.5)*dy
    xx,yy=np.meshgrid(xs,ys)
    centers=(-pitch/2,pitch/2)
    def frac(coord,cell,a,b):
        return np.clip((np.minimum(coord+cell/2,b)-np.maximum(coord-cell/2,a))/cell,0,1)
    # 220 nm silicon film, exact cell-volume fraction including partial edges.
    cores=[frac(xx,dx,c-width/2,c+width/2)*frac(yy,dy,-.11,.11) for c in centers]
    conductivity=1.38+(148.-1.38)*(cores[0]+cores[1])
    if trench_width>0.:
        # Deep air-isolation trenches (k_air = 0.026 W/m/K) flanking the heated arm
        # without overlapping either silicon waveguide core or the heater strip.
        clearance=max(width/2,heater_width/2)+0.5
        inner_max_w=max(0.,pitch-width/2-clearance-0.3)
        tw_in=min(trench_width,inner_max_w)
        y_bot=max(-3.8,cladding_thickness-trench_depth)
        trench_mask=np.zeros_like(conductivity)
        if tw_in>0.05:
            x_in_hi=centers[1]-clearance
            x_in_lo=max(centers[0]+width/2+0.3,x_in_hi-tw_in)
            if x_in_hi>x_in_lo:
                trench_mask=np.maximum(trench_mask,frac(xx,dx,x_in_lo,x_in_hi)*frac(yy,dy,y_bot,y_top))
        x_out_lo=centers[1]+clearance
        x_out_hi=x_out_lo+trench_width
        trench_mask=np.maximum(trench_mask,frac(xx,dx,x_out_lo,x_out_hi)*frac(yy,dy,y_bot,y_top))
        # Preserve Si cores strictly; apply air conductivity only in cladding/BOX cells.
        trench_mask=trench_mask*(1.-np.clip(cores[0]+cores[1],0.,1.))
        conductivity=conductivity*(1.-trench_mask)+0.026*trench_mask
    # Heater cross-section independent of mesh (0.25 um thick at y=cladding_thickness).
    src=frac(xx,dx,centers[1]-heater_width/2,centers[1]+heater_width/2)*frac(yy,dy,cladding_thickness-.125,cladding_thickness+.125)
    rhs=src.ravel()/(src.sum()*dx*dy*1e-12)
    rows=[];cols=[];vals=[]
    for j in range(ny):
        for i in range(nx):
            idx=j*nx+i
            diag=0.
            # T=0 at the bottom face, half-cell distance to its sink.
            if j==0:diag+=2*conductivity[j,i]/(dy*1e-6)**2
            for a,b,h in ((i+1,j,dx),(i-1,j,dx),(i,j+1,dy),(i,j-1,dy)):
                if not (0<=a<nx and 0<=b<ny):continue  # insulated face
                v=2*conductivity[j,i]*conductivity[b,a]/(conductivity[j,i]+conductivity[b,a])/(h*1e-6)**2
                diag+=v
                rows.append(idx);cols.append(b*nx+a);vals.append(-v)
            rows.append(idx);cols.append(idx);vals.append(diag)
    A=sp.csr_matrix((vals,(rows,cols)),shape=(nx*ny,nx*ny));u=sl.spsolve(A,rhs)
    T=u.reshape(ny,nx);lo,up=(float((T*c).sum()/c.sum()) for c in cores)
    if not 0<=lo<up:raise ValueError("thermal model has invalid differential temperature")
    # Bulk coefficient approximation, unity thermal overlap, differential phase.
    dt_pi=1.55e-6/(2*dn_dt*length*1e-6)
    p_pi_mw=dt_pi/(up-lo)*length*1e-6*1000
    drive_mw=float(heater_power_mw) if heater_power_mw is not None else p_pi_mw
    w_per_m=(drive_mw*1e-3)/(length*1e-6)
    T_k=ambient_k+T*w_per_m
    delta_t_core=up*w_per_m
    delta_t_adj=lo*w_per_m
    r_th_k_per_mw=delta_t_core/max(drive_mw,1e-12)
    # Outer lateral boundary temperature-rise ratio as heat-flux truncation indicator.
    edge_rise=float(max(T[:,0].max(),T[:,-1].max()))
    boundary_flux_ratio=edge_rise/max(float(T.max()),1e-12)
    residual=float(np.linalg.norm(A@u-rhs)/np.linalg.norm(rhs))
    out=dict(
        width_um=width,
        pitch_um=pitch,
        trench_width_um=trench_width,
        p_pi_mw=p_pi_mw,
        relative_thermal_crosstalk=lo/up,
        crosstalk_ratio=lo/up,
        delta_t_core_k=delta_t_core,
        delta_t_adjacent_k=delta_t_adj,
        max_t_heater_k=float(T_k.max()),
        min_t_k=float(T_k.min()),
        r_th_k_per_mw=r_th_k_per_mw,
        heater_power_mw=drive_mw,
        boundary_flux_ratio=boundary_flux_ratio,
        thermal_residual=residual,
    )
    if return_field:
        out["x_m"]=(xs*1e-6).tolist()
        out["y_m"]=(ys*1e-6).tolist()
        out["T_K"]=T_k.tolist()
        out["core_mask"]=cores[1].tolist()
        out["domain_mask"]=np.ones_like(T_k).tolist()
    return out

# Explicit model assumptions, not calibrated taper/bend parameters.
TAPER_LENGTH_UM=15.0
ADIABATIC_SCALE_UM=5.0
DELTA_X_UM=.10  # 100 nm equivalent lateral-offset stress, not etch-width tolerance
ALPHA_DB_PER_CM=2.0

def interface_overlap(width,wl,delta_x=DELTA_X_UM):
    """Perturbed overlap from numerical eigenvectors; no empirical TE1 curve."""
    np,_,_=deps()
    if not math.isfinite(delta_x) or abs(delta_x)>.5:raise ValueError("invalid lateral offset")
    n0,n1,res,v0,v1=solve_modes(width,wl)
    _,_,rinc,inc,_=solve_modes(.50,wl)
    x=(np.arange(len(inc))-(len(inc)-1)/2)*.035
    shifted=np.interp(x-delta_x,x,inc,left=0.,right=0.)
    shifted=shifted/np.linalg.norm(shifted)
    a=float(abs(np.vdot(v0,shifted))**2)
    b=float(abs(np.vdot(v1,shifted))**2) if n1 is not None else 0.
    return n0,n1,max(res,rinc),a,b

def taper_efficiency(o0,o1):
    # Per-transition TE0 power: mode-mismatch not already assigned to TE1
    # is suppressed by a finite-length adiabatic heuristic. TE1 stress is
    # not suppressed, providing a conservative separate leakage diagnostic.
    suppression=1/(1+(TAPER_LENGTH_UM/ADIABATIC_SCALE_UM)**2)
    return max(0.,min(1.,1-o1-max(0.,1-o0-o1)*suppression))

def simulate(spec):
    np,_,_=deps();validate_spec(spec)
    if spec.get("fidelity_tier")!="L1_fast_physics" or spec["execution_mode"]!="demo":raise ValueError("explicit offline L1 tier required")
    b=spec["wavelength_nm"];grid=[b["start"]+(b["stop"]-b["start"])*i/(b["points"]-1) for i in range(b["points"])]
    if len(grid)*len(spec["widths_um"])>1024:raise ValueError("L1 eigenmode sample budget exceeded")
    error=spec["width_error_nm"];L=spec["arm_length_um"];primary=[];held=[];leak=[];hleak=[];native=[];mode_data={};worst=0.
    def modes(w,nm):
        nonlocal worst
        n0,n1,res,a,b=interface_overlap(w,nm/1000)
        worst=max(worst,res)
        mode_data[(w,nm)]=dict(width_um=w,wavelength_nm=nm,te0_neff=n0,te1_neff=n1,eigen_residual=res,te0_overlap=a,te1_overlap=b)
        return n0,taper_efficiency(a,b),b
    for w in spec["widths_um"]:
        def points(a,b):
            rows=[];le=[]
            for nm in grid:
                n1,o1,l1=modes(w+a/1000,nm);n2,o2,l2=modes(w+b/1000,nm)
                phase=2*math.pi*L*(n1-n2)/(nm/1000)+.036
                # Each arm has two tapers; o1/o2 is power per taper.
                # The field amplitude through two tapers is eta, times
                # sqrt(propagation power); ideal input and 52/48 output MMI.
                propagation=10**(-ALPHA_DB_PER_CM*(L+2*TAPER_LENGTH_UM)*1e-4/10)
                aa=o1*math.sqrt(propagation/2);bb=o2*math.sqrt(propagation/2)
                p3=abs(math.sqrt(.52)*aa*complex(math.cos(phase),math.sin(phase))+math.sqrt(.48)*bb)**2
                p4=abs(math.sqrt(.48)*aa*complex(math.cos(phase),math.sin(phase))-math.sqrt(.52)*bb)**2
                rows.append(power_point(nm,p3,p4));le.append(max(l1,l2))
            return rows,le
        for a in (-error,0,error):
            rows,le=points(a,0)
            primary.append(dict(width_um=w,corner_nm=a,points=rows));leak.extend(le)
            native.append(dict(width_um=w,corner_nm=a,p3_wavelength_nm=grid,p4_wavelength_nm=grid,p3=[p["p3"] for p in rows],p4=[p["p4"] for p in rows]))
        for a in (-error/2,error/2):
            rows,le=points(a,-a);held.append(dict(width_um=w,upper_offset_nm=a,lower_offset_nm=-a,points=rows));hleak.extend(le)
    heats=[thermal(w,L) for w in spec["widths_um"]];worst=max(worst,*[x["thermal_residual"] for x in heats])
    r=summarize(spec,primary,"l1-fdms-tmm")
    r.update(validation_status="needs_review",summary="Numerical scalar EIM/finite-difference/TMM and steady thermal model; requires mesh and physical model review.",
        fidelity_tier="L1_fast_physics",estimated_unit_cost=10,solver_adapter="l1-fdms-tmm",native_spectra=native,te1_leakage=leak+hleak,heldout_spectra=held,thermal_estimates=heats,mode_data=list(mode_data.values()),
        solver_telemetry=dict(residual=worst,diverged=False,status="converged" if worst<=1e-6 else "not_converged"),
        model_assumptions=["Symmetric silica-clad 220 nm TE slab EIM; scalar lateral Dirichlet finite difference, dx=35 nm; no vector/polarization or bend model.","15 um per taper; TE0 per-transition power eta=1-b-(1-a-b)/(1+(15/5)^2), where a,b are shifted fundamental-to-TE0/TE1 overlap powers; 5 um adiabatic scale and 2 dB/cm propagation loss are illustrative assumptions, not solved taper transmission. Fixed 100 nm equivalent lateral-offset stress (not linewidth error) by interpolating the numerical input eigenfield; TE1 is zero only at EIM cutoff, otherwise raw perturbed overlap, not actual bend leakage or a monotone width law.", "Ideal constant MMI splitting; fixed nominal phase, no per-corner retuning.", "Steady 2D cell-centred thermal FVM, 220 nm Si and SiO2 subcell volume-fraction conductivity, harmonic face flux; bottom T=0, top and both side faces adiabatic; 3 um x 250 nm heater at y=1 um, bulk thermo-optic coefficient and unity overlap."])
    return r
