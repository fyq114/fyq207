*==============================================================
* 05_battery2.do  被解释变量筛选
*==============================================================
clear all
set more off
set linesize 200
global raw "D:/金融大数据"
global out "C:/Users/32639/WorkBuddy/金融大数据/output"

*---- 漂绿 ----
use "$raw/上市公司-漂绿数据2009-2024/最终结果：gws漂绿2024.dta", clear
rename code stkcd_s
gen stkcd = real(stkcd_s)
keep stkcd year gws esgdis esgper
drop if missing(stkcd)
duplicates drop stkcd year, force
save "$out/_gws.dta", replace

*---- 两套DID 分别合并 ----
foreach shock in gf cb {
    if "`shock'"=="gf"  local f "$raw/上市公司 控制变量_含绿色金融DID.dta"
    if "`shock'"=="cb"  local f "$out/_base.dta"
    use "`f'", clear
    merge 1:1 stkcd year using "$out/_fc.dta",  keep(master match) nogen
    merge 1:1 stkcd year using "$out/_pat.dta", keep(master match) nogen
    merge 1:1 stkcd year using "$out/_gws.dta", keep(master match) nogen
    merge 1:1 stkcd year using "$out/_co2.dta", keep(master match) nogen
    keep if inrange(year,2011,2024)
    gen SA  = abs(SA_raw)
    gen lpat = ln(1+patent_apply)
    gen linv = ln(1+inv_apply)
    gen lnSize = Size
    gen lnBoard = ln(Board)
    gen lnAge  = ln(1+ListAge)
    egen firmid = group(stkcd)
    egen cityid = group(所属城市)
    global X1 "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"
    global X0 "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ"

    di "@@@@@@@@@@ SHOCK = `shock' @@@@@@@@@@"
    foreach dv in SA FC KZ WW lpat linv co2int lnco2int gws {
        capture confirm variable `dv'
        if !_rc {
            if "`dv'"=="SA" {
                quietly reghdfe `dv' DID $X0, absorb(firmid year) vce(cluster firmid)
            }
            else if "`dv'"=="co2int" | "`dv'"=="lnco2int" {
                quietly reghdfe `dv' DID $X1 if has_co2==1, absorb(firmid year) vce(cluster firmid)
            }
            else {
                quietly reghdfe `dv' DID $X1, absorb(firmid year) vce(cluster firmid)
            }
            local b = _b[DID]
            local s = _se[DID]
            local p = 2*ttail(e(df_r), abs(`b'/`s'))
            local n = e(N)
            di "`shock'  `dv'  b=" %9.5f `b' "  se=" %9.5f `s' "  p=" %6.4f `p' "  N=" `n'
        }
    }
}
