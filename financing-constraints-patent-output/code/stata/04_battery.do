*==============================================================
* 04_battery.do  被解释变量筛选（绿色金融 / 跨境电商 两套DID）
*==============================================================
clear all
set more off
set linesize 200
global raw "D:/金融大数据"
global out "C:/Users/32639/WorkBuddy/金融大数据/output"

* 漂绿
use "$raw/上市公司-漂绿数据2009-2024/最终结果：gws漂绿2024.dta", clear
describe, short
di "变量：" 
ds
