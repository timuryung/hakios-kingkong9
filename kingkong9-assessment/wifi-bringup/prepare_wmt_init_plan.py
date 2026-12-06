"""Extract a reviewable MT6789 command plan. Does not send commands."""
from pathlib import Path
import hashlib,json,re
p=Path(__file__).resolve().parent
ref=p/'reference-mt6789';source=(ref/'wmt_ic_soc.c').read_text()
config=json.loads((p/'wmt-platform-options.json').read_text())
assert config['value']=='0x7080ca8'
cfg=config['phone_config']
def array(name):
    body=re.search(r'static UINT8 '+re.escape(name)+r'\[\]\s*=\s*\{(.*?)\};',source,re.S)[1]
    body=re.sub(r'/\*.*?\*/','',body,flags=re.S)
    return [int(x,16) for x in re.findall(r'0x[0-9a-fA-F]+',body)]
steps=[]
def add(name,cmd,evt,patch=None,**info):
    tx=array(cmd);rx=array(evt)
    for pos,value in (patch or {}).items():tx[pos]=value
    assert tx[0]==1 and len(tx)==4+tx[2]+(tx[3]<<8)
    assert rx[0]==2 and tx[1]==rx[1]
    steps.append(dict(name=name,command=bytes(tx).hex(' '),reply_prefix=bytes(rx).hex(' '),
        vendor_compares_bytes=len(rx),declared_reply_bytes=4+rx[2]+(rx[3]<<8),
        reply_length_requires_capture=len(rx)!=4+rx[2]+(rx[3]<<8),**info))
add('set MT6789 chip ID','WMT_SET_CHIP_ID_CMD','WMT_SET_CHIP_ID_EVT',{5:0x89,6:0x67})
add('query analog die','WMT_QUERY_A_DIE_CMD','WMT_QUERY_A_DIE_EVT',
    variable_reply='Vendor reads and compares only five bytes although its WMT length field declares nine. Capture actual STP payload; do not assume trailing chip-ID bytes.')
add('LTE coexistence table 3','WMT_COEX_IS_LTE_PROJ_CMD','WMT_COEX_SPLIT_MODE_EVT',delay_before_us=5000)
tssi=cfg['bt_tssi_target']
add('TSSI configuration','WMT_BT_TSSI_FROM_WIFI_CONFIG_CMD','WMT_BT_TSSI_FROM_WIFI_EVENT',
    {4:0x10,5:cfg['bt_tssi_from_wifi'],6:tssi&255,7:tssi>>8})
assert cfg['wifi_ant_swap_mode']==1
add('phone antenna selection','WMT_WIFI_ANT_SWAP_CMD','WMT_WIFI_ANT_SWAP_EVT',
    {6:cfg['wifi_main_ant_polarity'],7:cfg['wifi_ant_swap_ant_sel_gpio']})
add('RF calibration','WMT_CORE_START_RF_CALIBRATION_CMD','WMT_CORE_START_RF_CALIBRATION_EVT',
    radio_calibration=True,requires_separate_bounded_native_validation=True)
for cmd,op,name in (
    ('WMT_COEX_CONFIG_BT_CTRL_CMD',0x1e,'BT coexistence control'),
    ('WMT_COEX_CONFIG_ADDJUST_OPP_TIME_RATIO_CMD',0x1f,'opportunity ratio'),
    ('WMT_COEX_CONFIG_ADDJUST_BLE_SCAN_TIME_RATIO_CMD',0x20,'BLE scan ratio')):
    add(name,cmd,'WMT_COEX_SPLIT_MODE_EVT',{4:op},
        omitted_config_fields='Zero initialized by wmt_conf.c; absent from this phone WMT_SOC.cfg.')
strap=json.loads((p/'android-fm-strap.json').read_text())
assert strap['default_fm']==strap['observed_fm']==2
add('phone FM strap','WMT_STRAP_CONF_CMD_FM_COMM','WMT_STRAP_CONF_EVT',{5:strap['observed_fm']},
    runtime_evidence='android-fm-strap.json: observed vendor launcher field and binary initialization both2')
out=dict(chip='MT6789',analog_die='MT6631',native_commands_sent=False,ready_to_execute=False,
    prerequisites=['Recovered native full-STP negotiation proof',
        'Bound RF calibration and verify MCU reset/full EMI restoration afterward'],
    omitted=['No old MT6768 PDA patch transfer: OPT_DISABLE_ROM_PATCH_DWN',
        'No wifi_config byte array in phone config','No separate VCN33_WIFI toggle for MT6631',
        'No saved-network or credential read'],steps=steps,
    sources={f:hashlib.sha256((ref/f).read_bytes()).hexdigest() for f in
             ('wmt_ic_soc.c','mt6789.c','wmt_conf.c','wmt_func.c')},
    wlan_note='SoC Wi-Fi enable invokes the WLAN probe; it is not a WMT WIFI function-on command.')
(p/'wmt-init-plan.json').write_text(json.dumps(out,indent=2)+'\n')
print('Prepared',len(steps),'vendor-derived steps; FM strap2 confirmed. Native full-mode proof and bounded calibration remain prerequisites.')
