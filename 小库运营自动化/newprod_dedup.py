# 通用版 门店新品推荐：门店已上架 × 得库货盘（国贸店导出）比对去重 → 分板块推荐（只建议，不碰线上）
# 由首店 v4 newprod_hh.py 参数化而来（逻辑、阈值、口径一字不改；只把门店名/ID/路径/日期改成参数）。按 WA04 5.9 执行。
# v4（11-04）：执照经营范围问题只提醒（执照提醒列＋执照提醒清单），不剔除不限推荐；十三类、打假高风险剔除规则不变
# 去重逐层：①真条码（8–14位数字，非SKUID顶替）②标题清洗后 品牌+核心品名+规格 一致 ③rapidfuzz 相似度（≥85已有；70–85疑似；<70未上）
import pandas as pd, numpy as np, re, json, os, warnings
from rapidfuzz import fuzz, process
warnings.filterwarnings('ignore')
ATT='/cursor/stores/store-c8755e52-e959-488e-8acc-16f2f15ec5f0/grok-bot/agents/4c52ad7f-64e8-4b71-9853-5cdd1851b40f/attachments/'
DEKU_DEFAULT=ATT+'01M6GWY2KHE52GE70N59V7HY36.xlsx'   # 小新提供：得库 国贸店 门店商品（标准库，见 WA04 5.9）
SUMF_DEFAULT=ATT+'01M6GWY2M0TCNT8593V5WFCX4Q.xlsx'   # 小新提供：多店销售毛利汇总
BOARDS=['彩妆护肤','3C数码','日用百货','个护家清','礼品玩具','服饰穿搭','时尚潮玩','成人用品']
HI=85; LO=70
def board(t):   # 与 build_hh.py 同一口径
    if re.search('成人世界|成人用品|避孕|安全套|润滑|延时|情趣|计生|测孕|验孕|狼牙套|抠指套',t): return '成人用品'
    if re.search('数码|键盘|鼠标|耳机|充电|数据线|音箱|手机|电脑|自拍|蓝牙|充电宝',t): return '3C数码'
    if re.search('饰品|发饰|耳环|耳钉|项链|手链|戒指|配饰|美甲|穿戴甲|发夹|发圈|假发',t): return '时尚潮玩'
    if re.search('玩具|积木|盲盒|礼品|礼盒|送礼|公仔|手办|礼物',t): return '礼品玩具'
    if re.search('丝袜|内裤|衣物|袜|帽|围巾|拖鞋|睡衣|家居服|内衣|文胸|披肩|手套|鞋|泳装|泳衣|裙|T裤|衣帽',t): return '服饰穿搭'
    if re.search('洗发|沐浴|牙膏|牙刷|口腔|漱口|身体|美发|护发|男士|卫生巾|姨妈|湿巾|纸巾|抽纸|洗衣|清洁|润体|护手|吹风|洗护|母婴|个人护理|安睡裤',t): return '个护家清'
    if re.search('口红|唇|护肤|面膜|卸妆|洁面|底妆|粉底|眼|眉|香水|防晒|小样|修容|定妆|睫毛|美妆|精华|面霜|乳液|化妆|爽肤水|气垫|BB|高光|腮红|彩妆',t): return '彩妆护肤'
    return '日用百货'
# ---- 合规口径（与 build_hh.py 一致）
BAD_BRANDS='梦颜添美|玛露碧|妙龄妍亮|VSESE|诺必行|蓝芝束|颖爱瑰宝|爱无可及|咪粒宝宝|珀斯|艾肤宝|艾优蜜儿|AYMR|Brimless|沙枣胶|姜萝桑'
FAKE_HI='非卖品|试用装|试用|勿拍|Sample|sample|免税|专柜尾货|内部渠道|分装|小样|中样'
BIGB='雅诗兰黛|兰蔻|迪奥|Dior|DIOR|香奈儿|CHANEL|圣罗兰|YSL|阿玛尼|ARMANI|海蓝之谜|植村秀|CPB|肌肤之钥|科颜氏|馥蕾诗|欧舒丹|娇韵诗|SK-?II|资生堂|魅可|NARS|娇兰|赫莲娜|修丽可|理肤泉|雅漾|薇姿|欧莱雅|玉兰油|OLAY|Olay|宝娜斯'
C13=[('危险化学品','冷烟花|仙女棒|烟花|鞭炮|爆竹|农药|杀虫剂'),('保护动植物及捕杀工具','象牙|犀牛角|穿山甲|玳瑁|捕鸟|捕兽|弹弓'),('烟草及电子烟','香烟|烟草|电子烟|烟弹|雾化棒|尼古丁'),
     ('管制药品','处方药|含药创可贴|创可贴'),('管制刀具','匕首|弹簧刀|跳刀|蝴蝶刀|军刀|刺刀|开刃'),('仿真枪','仿真枪|水弹枪|BB弹|软弹枪|玩具枪'),('赌博彩票','刮刮乐|彩票|赌具|老虎机'),
     ('三类医疗器械','隐形眼镜|美瞳|护理液|延时套|延时安全套'),('人民币仿制品','练功券|道具钞|点钞练功'),('上门服务','上门服务|到家服务'),('海鲜卡券','海鲜卡|海鲜券|提货券'),
     ('封建迷信','冥币|纸扎|纸钱|烧纸|开光'),('限制进口水果','进口水果|车厘子')]
X13={'危险化学品':'睫毛|绚舞','保护动植物及捕杀工具':'象牙白|象牙色|象牙','赌博彩票':'眉刀','三类医疗器械':'眼镜盒|伴侣盒|收纳盒|私处|私密|洗眼液|双联盒'}
def c13(n):
    for c,p in C13:
        if re.search(p,n) and not (c in X13 and re.search(X13[c],n)): return c
    return ''
ADULT='成人用品|成人玩具|情趣|延时|润滑|狼牙套|抠指套|跳蛋|震动棒|飞机杯|制服诱惑'
MED='避孕套|安全套|验孕|测孕|排卵|体温计|血压计|(?<!机)械|医用(?!口罩)|创可贴|暖宫贴|冷敷贴|敷料'
ELEC='吹风|风扇|卷发棒|直发器|直发梳|夹板|电动牙刷|美容仪|电热|加湿器|暖手宝|电子秤|电子称|体重秤|电动剃须|脱毛仪|按摩仪|护颈仪|筋膜枪|剃须刀|理发器|电推剪|洁面仪|冲牙器|足浴盆|足浴器|足浴桶|电吹|烫发梳|美甲灯|光疗灯|烤灯|电动|电蚊拍|电热毯|暖风机|蒸脸|卷发器|按摩器|小风扇'
ELEC_X='手动|假发|接发|发膏|软化剂|贴片|充电宝|移动电源|数据线|充电器|充电头|一次性|水枪|玩具'
COSM='发胶|定型喷雾|发蜡|发泥|啫喱|摩丝|干发喷雾|蓬蓬粉|面膜|面霜|精华|乳液|爽肤水|化妆水|柔肤水|防晒|口红|唇釉|唇泥|唇彩|唇膏|唇油|润唇|粉底|气垫|香水|香氛喷雾|眼霜|洁面|洗面奶|卸妆|护手霜|身体乳|润体乳|素颜霜|BB霜|CC霜|隔离霜|眼影|睫毛膏|眼线|眉笔|眉粉|眉膏|腮红|散粉|蜜粉|粉饼|定妆|遮瑕|高光|修容|染发|烫发|发膜|精油|止汗|香体|指甲油|甲油胶|祛痘|美白|爽身粉|安瓶|原液|面部护理|护肤'
NONCOSM='墨镜|太阳镜|眼镜|遮阳|雨伞|太阳伞|晴雨伞|防晒衣|防晒袖|冰袖|防晒帽|防晒口罩'   # v4：防晒类服饰配件不按化妆品提醒
WASH='洗发|沐浴|护发素|牙膏|漱口水|洗手液'
JUNK='0元|福利|赠品|补差价|邮费|运费|测试|拍下|勿拍|单拍不送|不单独发货|加购'
SEASON='保湿|补水|护手|润唇|秋冬|加绒|加厚|保暖|暖宝宝|暖贴|发热|羊毛|毛绒|围巾|手套|热水袋|雨伞|雨衣|雨鞋|雨靴|防风'

def run(store_full, store_short, city, mt_id, src, outd, date8, deku=None, sumf=None, topn=30, opts=None):
    # opts（可选，来自门店 config 的 newprod 段；缺省＝首店 v4 原口径，输出不变）：
    #   npnote 价格说明原文；susp_sheet 疑似 sheet 名；season_label 应季标签；
    #   lic_rules 执照提醒类别规则 [{cat,name,cls,board,x,extra}]（按顺序命中第一条）；lic_fmt='prefix' 时提醒文案以 WA04 5.9 原文开头；
    #   lic_desc 说明页「执照提醒」口径文字；wash_note=False 不加「洗护类按化妆品管理」备注（执照已含化妆品零售的店）
    """门店已上架明细 × 得库货盘 三层去重 → 八板块 Top N 推荐。返回 SimpleNamespace（含 STATS、RECt、LICt、REC、C、F、HBAR、OUTX、write_xlsx 等）。"""
    ST, SH, CN, MT, D8, TOPN = store_full, store_short, city, str(mt_id), date8, topn
    SRC=src; SRCNAME=os.path.basename(src); DEKU=deku or DEKU_DEFAULT; SUMF=sumf or SUMF_DEFAULT
    OUTD=outd if outd.endswith('/') else outd+'/'; OUTX=OUTD+f'{SH}_新品推荐_得库货盘去重_{D8}.xlsx'; OUTJ=OUTD+f'去重统计_{D8}.json'
    OP=opts or {}
    NPNOTE=OP.get('npnote') or f'采购价是国贸店参考价，{SH}进货渠道和价格待核'
    SUSP_SHEET=OP.get('susp_sheet','疑似已有_人工确认'); SEASON_LBL=OP.get('season_label','入冬多雨应季')
    LIC_RULES=OP.get('lic_rules'); LIC_FMT=OP.get('lic_fmt'); WASH_NOTE=OP.get('wash_note',True)
    # ---- 读入
    def num(s): return pd.to_numeric(s,errors='coerce')
    X=pd.read_excel(SRC,dtype=str).iloc[1:].copy()   # 第1行为字段说明，剔除
    X['商品名称']=X['商品名称'].fillna('').str.replace('\ufffc','',regex=False).str.strip(); X['规格名称']=X['规格名称'].fillna('')
    X['条码']=X['条形码(upc/ean等)'].fillna('').str.strip()
    SALE_VALS=X['售卖状态'].value_counts().to_dict()
    H=X[X['售卖状态'].isin(['售卖中','已上架'])].copy(); HOFF=X[X['售卖状态']=='已下架'].copy()
    G=pd.read_excel(DEKU,'门店商品',dtype=str); G['商品名称']=G['商品名称'].fillna('').str.strip(); G['规格名称']=G['规格名称'].fillna('')
    Z=pd.read_excel(SUMF,dtype=str); Z=Z[Z['序号']!='汇总'].copy()
    for c in ['总销量','日均商品销量','动销门店数','商品在售门店数']: Z[c]=num(Z[c].str.replace(',',''))
    Z['汇总毛利率']=num(Z['商品毛利率'].str.rstrip('%'))/100
    N_G=len(G); N_GSPU=G['SPUID'].nunique(); N_H=len(H); N_HSPU=H['商品名称'].nunique()

    # ---- 条码
    def realbars(bc,sku=None):
        out=[]
        for p in re.split(r'[,，;；/\s]+',str(bc or '')):
            if re.fullmatch(r'\d{8,14}',p) and p!=sku: out.append(p)
        return out
    G['SKU顶替条码']=(G['商品条码'].fillna('')==G['SKUID'])
    G['真条码']=G.apply(lambda r:[] if r['SKU顶替条码'] else realbars(r['商品条码'],r['SKUID']),axis=1)
    H['真条码']=H['条码'].apply(realbars); HOFF['真条码']=HOFF['条码'].apply(realbars)
    HBAR=set(b for l in H['真条码'] for b in l); HOFFBAR=set(b for l in HOFF['真条码'] for b in l)

    # ---- 品牌词典（得库品牌列＋汇总品牌列）
    GEN={'其他品牌','其他','无品牌','通用','品牌','其它','无','自有品牌','国产','进口','日本','韩国','女士','男士','儿童','宝宝','新款','网红','官方'}
    def aliases(b):
        b=str(b or '').strip()
        if not b or b in GEN or b=='nan': return []
        out=[]
        for p in re.split(r'[（）()/\\|·\s]+',b):
            p=p.strip()
            if not p or p in GEN: continue
            if re.search('[\u4e00-\u9fff]',p):
                if len(p)>=2: out.append(p.lower())
            elif len(p)>=3: out.append(p.lower())
        return out
    BR={}
    for b in pd.concat([G['品牌名称'],Z['商品品牌名称']]).dropna().unique():
        for a in aliases(b): BR.setdefault(a,str(b))
    ALIAS=sorted(BR,key=len,reverse=True)
    ARE=re.compile('|'.join(re.escape(a) for a in ALIAS))
    def find_brand(t):
        t=t.lower(); m=ARE.findall(t)
        return BR[max(m,key=len)] if m else ''
    # ---- 规格
    UNIT=r'(ml|毫升|kg|千克|g|克|l|升|片|只|支|包|条|抽|粒|对|双|贴|袋|瓶|盒|张|枚|卷|cm|mm)'
    SPRE=re.compile(r'(\d+(?:\.\d+)?)\s*'+UNIT+r'(?![a-z])',re.I)
    CNT={'片','只','支','包','条','抽','粒','对','双','贴','袋','瓶','盒','张','枚','卷'}
    def specs(t):
        s=set()
        for v,u in SPRE.findall(str(t)):
            u=u.lower(); v=float(v)
            if u in ('毫升',): u='ml'
            if u in ('克',): u='g'
            if u in ('kg','千克'): u,v='g',v*1000
            if u in ('l','升'): u,v='ml',v*1000
            if u in CNT and v==1: continue
            s.add(f'{v:g}{u}')
        return frozenset(s)
    MOD='进店必买|官方正品|正品保证|正品|小样|官方|旗舰店|旗舰|新品|新款|热卖|爆款|现货|网红|同款|限时|特价|秒杀|福利|赠品|非卖品|介意勿拍|勿拍|试用装|国货精选|包邮|推荐|必买|专柜|品牌|随机发货|随机|款式随机'
    def clean(t):
        t=str(t)
        t=re.sub(r'【[^】]*】|\[[^\]]*\]|（[^）]*）|\([^)]*\)','',t)
        t=re.sub(MOD,'',t,flags=re.I)
        t=SPRE.sub('',t)
        t=re.sub(r'/\s*\d*\s*[个只支条包盒瓶袋片对双件套张枚卷台把副]','',t)
        return re.sub(r'[^0-9a-z\u4e00-\u9fff]','',t.lower())
    def core(t,brand):
        c=clean(t)
        for a in aliases(brand): c=c.replace(clean(a),'')
        return c
    for D in (H,HOFF):
        D['品牌x']=D['商品名称'].apply(find_brand); D['清洗名']=D['商品名称'].apply(clean)
        D['核心']=D.apply(lambda r:core(r['商品名称'],r['品牌x']),axis=1); D['规格x']=(D['商品名称']+' '+D['规格名称']).apply(specs)
    G['品牌x']=G.apply(lambda r:r['品牌名称'] if str(r['品牌名称']) not in GEN and pd.notna(r['品牌名称']) else find_brand(r['商品名称']),axis=1).fillna('')
    G['清洗名']=G['商品名称'].apply(clean); G['核心']=G.apply(lambda r:core(r['商品名称'],r['品牌x']),axis=1); G['规格x']=(G['商品名称']+' '+G['规格名称']).apply(specs)

    # ---- ① 真条码
    G['层']=''; G['命中门店商品']=''; G['相似度']=np.nan
    m1=G['真条码'].apply(lambda l:any(b in HBAR for b in l))
    G.loc[m1,'层']='①真条码'
    bar2name={b:n for l,n in zip(H['真条码'],H['商品名称']) for b in l}
    G.loc[m1,'命中门店商品']=G.loc[m1,'真条码'].apply(lambda l:next(bar2name[b] for b in l if b in bar2name))
    # ---- ② 品牌+核心品名+规格
    K2={}
    for b,c,s,n in zip(H['品牌x'],H['核心'],H['规格x'],H['商品名称']):
        if b and len(c)>=2: K2.setdefault((b,c,s),n)
    def k2(r):
        if r['层'] or not r['品牌x'] or len(r['核心'])<2: return ''
        return K2.get((r['品牌x'],r['核心'],r['规格x']),'')
    hit2=G.apply(k2,axis=1); m2=hit2!=''
    G.loc[m2,'层']='②品牌+品名+规格'; G.loc[m2,'命中门店商品']=hit2[m2]
    # ---- ③ 相似度（rapidfuzz）：清洗后名称 fuzz.ratio；两边品牌一致时再用 jieba 分词的 token_set_ratio 补一档（取 max(ratio, 0.5·ratio+0.5·token_set)）
    #      保护：两边品牌都识别出且不同→记≤60；两边都有规格且不重合→记≤84（同系列不同容量进人工确认）
    import jieba, logging; jieba.setLogLevel(logging.ERROR)
    def seg(x): return ' '.join(w for w in jieba.lcut(x) if w.strip())
    HN=H.drop_duplicates('商品名称').reset_index(drop=True); HN['分词']=HN['核心'].apply(seg)
    rest=G[G['层']==''].index
    M=process.cdist(G.loc[rest,'清洗名'].tolist(),HN['清洗名'].tolist(),scorer=fuzz.ratio,workers=-1,dtype=np.uint8).astype(float)
    gb=G.loc[rest,'品牌x'].tolist(); gc=G.loc[rest,'核心'].apply(seg).tolist(); hb=HN['品牌x'].tolist(); gs=G.loc[rest,'规格x'].tolist(); hs=HN['规格x'].tolist()
    hb_arr=np.array(hb,dtype=object)
    for i in range(len(rest)):
        row=M[i]
        if gb[i]:
            diff=(hb_arr!='')&(hb_arr!=gb[i]); row[diff]=np.minimum(row[diff],60)
        best,bj=-1,0
        for j in np.argsort(-row)[:10]:
            sc=row[j]
            if gb[i] and hb[j]==gb[i]: sc=max(sc,0.5*sc+0.5*fuzz.token_set_ratio(gc[i],HN.at[j,'分词']))
            if gs[i] and hs[j] and not (gs[i]&hs[j]): sc=min(sc,84)
            if sc>best: best,bj=sc,j
        G.loc[rest[i],'相似度']=round(best,1); G.loc[rest[i],'命中门店商品']=HN.loc[bj,'商品名称']
    m3=G['层'].eq('')&(G['相似度']>=HI); G.loc[m3,'层']='③相似度≥85'
    m3b=G['层'].eq('')&(G['相似度']>=LO); G.loc[m3b,'层']='③疑似70–85'
    G.loc[G['层'].eq(''),'层']='未上（<70）'
    # 门店已下架同款（只做标注，口径仍按已上架）
    G['门店已下架同款']=G.apply(lambda r:any(b in HOFFBAR for b in r['真条码']) or (r['清洗名'] in set(HOFF['清洗名'])),axis=1)

    # ---- 关联多店汇总：SKUID→真条码→名称
    G['售价']=num(G['美团闪购渠道售价']); G['采购价n']=num(G['采购价']); G['月销n']=num(G['月销量']).fillna(0)
    zs=Z.drop_duplicates('SKU').set_index('SKU'); zb=Z[Z['商品条码'].fillna('').str.fullmatch(r'\d{8,14}')].drop_duplicates('商品条码').set_index('商品条码')
    zn=Z.assign(k=Z['商品名称'].fillna('')+'|'+Z['规格'].fillna('')).drop_duplicates('k').set_index('k')
    def zrow(r):
        if r['SKUID'] in zs.index: return zs.loc[r['SKUID']],'SKUID'
        for b in r['真条码']:
            if b in zb.index: return zb.loc[b],'条码'
        k=r['商品名称']+'|'+r['规格名称']
        if k in zn.index: return zn.loc[k],'名称'
        return None,''
    zz=G.apply(zrow,axis=1)
    G['汇总关联']=[z[1] for z in zz]
    for c in ['总销量','动销门店数','商品在售门店数','汇总毛利率','日均商品销量']: G[c]=[(z[0][c] if z[0] is not None else np.nan) for z in zz]
    G['总销量']=G['总销量'].fillna(0); G['动销门店数']=G['动销门店数'].fillna(0)
    G['国贸毛利率']=(G['售价']-G['采购价n'])/G['售价']
    G['板块']=(G['总部店内分类'].fillna('')+'|'+G['商品名称']).apply(board)

    # ---- 合规与执照
    def lic(r):
        n=r['商品名称']; t=r['总部店内分类'] if pd.notna(r['总部店内分类']) else ''
        if LIC_RULES:
            for R in LIC_RULES:
                hit=(R.get('board') and r['板块'] in R['board']) or (R.get('name') and re.search(R['name'],n)) or (R.get('cls') and re.search(R['cls'],t))
                if hit and not (R.get('x') and re.search(R['x'],n)): return R['cat']
            return ''
        if r['板块']=='成人用品' or re.search(ADULT,n): return '成人用品'
        if re.search(MED,n): return '医疗器械'
        if re.search(ELEC,n) and not re.search(ELEC_X,n): return '电器'
        if r['板块']=='彩妆护肤' or re.search(COSM,re.sub(NONCOSM,'',n)) or re.search('面膜|彩妆|护肤|洁面|卸妆|香水|唇部|眼部|面部',t): return '化妆品'
        return ''
    G['十三类']=G['商品名称'].apply(c13)
    G['打假高风险']=np.where(G['商品名称'].str.contains(BAD_BRANDS,regex=True)|G['品牌x'].astype(str).str.contains(BAD_BRANDS,regex=True),'不合格通告品牌',np.where(G['商品名称'].str.contains(FAKE_HI,regex=True),'非卖品/试用装/小样单卖等高风险',''))
    G['执照类别']=G.apply(lic,axis=1)
    G['大牌']=G['商品名称'].str.contains(BIGB,regex=True)|G['品牌x'].astype(str).str.contains(BIGB,regex=True)

    # ---- 漏斗
    F=[('得库货盘 SKU 总数',N_G)]
    U=G[G['层'].isin(['未上（<70）'])].copy(); F.append((f'去重后：{CN}未上（<70）',len(U)))
    B=U[(G['售卖状态']=='售卖')&(U['采购价n']>0)&(U['售价']>0)&(U['商品类型']=='单品')]; F.append(('其中 售卖状态=售卖、有采购价、单品',len(B)))
    B=B[~B['商品名称'].str.contains(JUNK,regex=True)]; F.append(('剔除 0元/福利/赠品/补差价 等非正常商品后',len(B)))
    # 【WA07·5.15】新品要考虑毛利率，但「新品推荐毛利率门槛：暂不设门槛，仅显示」——暂不设门槛，仅显示；不按毛利率筛选或排除，毛利≤0 只标注
    B=B.copy(); B['毛利旗标']=B['国贸毛利率'].apply(lambda x: '毛利≤0·待核' if pd.notna(x) and x<=0 else ('毛利待算' if pd.isna(x) else ''))
    F.append(('候选（含毛利≤0，不剔；暂不设门槛，仅显示）',len(B)))
    F.append(('其中毛利≤0 已标注',int((B['毛利旗标']=='毛利≤0·待核').sum())))
    ex13=B[B['十三类']!='']; B=B[B['十三类']=='']; F.append((f'剔除 美团禁限售十三类（{len(ex13)}）后',len(B)))
    exfk=B[B['打假高风险']!='']; B=B[B['打假高风险']=='']; F.append((f'剔除 打假高风险（不合格通告品牌/非卖品·试用装·小样单卖等，{len(exfk)}）后',len(B)))
    # v4（11-04 03:27 Suwa）：执照经营范围问题只做提醒，不剔除、不限制排序与推荐
    C=B.copy(); LIC=C[C['执照类别']!=''].copy()
    F.append((f"其中涉及执照提醒（{'/'.join(R['cat'] for R in LIC_RULES) if LIC_RULES else '化妆品/成人用品/医疗器械/电器'}，照常排序，只提醒不剔除）",len(LIC)))
    F.append(('最终可推荐候选 SKU',len(C)))

    def rank(D):
        D=D.copy()
        for c,w in [('总销量',.35),('动销门店数',.25),('月销n',.2),('国贸毛利率',.2)]: D['_'+c]=D[c].rank(pct=True)*w
        D['综合分']=D[[c for c in D.columns if c.startswith('_')]].sum(axis=1).round(4)
        D=D.sort_values(['综合分','总销量','月销n'],ascending=False)
        # 同 SPU 只留一行（代表规格），注明其余规格数
        n=D.groupby('SPUID')['SKUID'].transform('count'); D['同款规格数']=n
        return D.drop_duplicates('SPUID')
    def reason(r,lic=False):
        s=[]
        if r['总销量']>0: s.append(f"全网多店销量{int(r['总销量']):,}、{int(r['动销门店数'])}店动销")
        else: s.append('多店汇总无销量记录')
        if r['月销n']>0: s.append(f"国贸月销{int(r['月销n'])}")
        s.append(f"国贸毛利率{r['国贸毛利率']*100:.0f}%"+("·毛利≤0待核" if r.get("毛利旗标")=="毛利≤0·待核" else ""))
        if re.search(SEASON,r['商品名称']): s.append(SEASON_LBL)
        if r['门店已下架同款']: s.append(f'{CN}后台有已下架同款，可核下架原因后恢复')
        return '；'.join(s)
    LICMSG='该品类不在执照经营范围内，上架前请确认执照/资质'   # 与 WA04 5.9 标注原文一致
    def lic_note(r):
        if not r['执照类别']: return ''
        if LIC_FMT=='prefix':
            x=[f"⚠执照提醒：{LICMSG}（{r['执照类别']}）"]
            ex=next((R.get('extra') for R in LIC_RULES if R['cat']==r['执照类别']),None)
            if ex: x.append(ex)
            return '；'.join(x)
        x=[f"⚠执照提醒（{r['执照类别']}）：{LICMSG}"]
        if r['执照类别']=='电器': x.append('须3C证书')
        if r['执照类别']=='医疗器械': x.append('核备案/注册证号；如属三类医疗器械，按十三类禁限售不上')
        if r['执照类别']=='化妆品' and re.search('染发|烫发|防晒|美白|祛斑|防脱|生发',r['商品名称']): x.append('特殊化妆品须国妆特字注册证')
        if r['执照类别']=='化妆品' and re.search('儿童|宝宝|婴|baby',r['商品名称'],re.I): x.append('儿童化妆品须小金盾')
        return '；'.join(x)
    def fmt(D,lic=False):
        o=pd.DataFrame({'板块':D['板块'],'排名':D.groupby('板块').cumcount()+1,'得库商品名':D['商品名称'],
          '规格':D['规格名称'].where(D['规格名称']!='','—')+np.where(D['同款规格数']>1,'（另有'+(D['同款规格数']-1).astype(str)+'个规格）',''),
          '条码':D.apply(lambda r:'、'.join(r['真条码']) if r['真条码'] else '无真条码（系统SKUID）',axis=1),
          '品牌':D['品牌x'].replace('',np.nan).fillna('—'),'采购价(国贸参考)':D['采购价n'].round(2),'国贸售价':D['售价'].round(2),
          '毛利率(国贸)':(D['国贸毛利率']*100).round(1).astype(str)+'%','毛利旗标':D['毛利旗标'] if '毛利旗标' in D.columns else '','多店汇总毛利率':D['汇总毛利率'].apply(lambda v:'—' if pd.isna(v) else f'{v*100:.1f}%'),
          '全网总销量':D['总销量'].astype(int),'动销门店数':D['动销门店数'].astype(int),'国贸月销量':D['月销n'].astype(int),
          '推荐理由':D.apply(reason,axis=1),'价格说明':NPNOTE})
        o.insert(3,'执照类别',D['执照类别'].replace('','—'))
        o.insert(4,'执照提醒',D.apply(lic_note,axis=1))
        o['备注']=D.apply(lambda r:'；'.join(x for x in ['洗护类法规上按化妆品管理，上架前请确认执照或资质（只提醒）' if WASH_NOTE and re.search(WASH,r['商品名称']) and not r['执照类别'] else '',
            '大牌/真伪差评关联品牌：须完整授权链＋进货凭证' if r['大牌'] else ''] if x) or '—',axis=1)
        if lic:
            o.insert(0,'是否进入推荐Top30',D['_入选'].map({True:'是',False:'否'}))
            o['排名']=D['_板块排名'].values
        return o
    CR=rank(C); CR['板块']=pd.Categorical(CR['板块'],BOARDS,ordered=True); CR=CR.sort_values(['板块','综合分'],ascending=[True,False])
    REC=CR.groupby('板块',observed=False).head(TOPN); REC_ALL_SPU=CR.groupby('板块',observed=False).size().to_dict()
    # 执照提醒清单：候选（同款合并后）里所有涉及执照提醒的 SPU，标是否进入 Top30，只汇总提醒
    CR['_板块排名']=CR.groupby('板块',observed=False).cumcount()+1; CR['_入选']=CR['_板块排名']<=TOPN
    LR=CR[CR['执照类别']!=''].copy()
    RECt=fmt(REC); LICt=fmt(LR,lic=True)
    REC_LIC_N={b:int(((REC['板块']==b)&(REC['执照类别']!='')).sum()) for b in BOARDS}
    SUSP=G[G['层']=='③疑似70–85'].copy().sort_values('相似度',ascending=False)
    SUSPt=pd.DataFrame({'得库商品名':SUSP['商品名称'],'规格':SUSP['规格名称'],'条码':SUSP.apply(lambda r:'、'.join(r['真条码']) if r['真条码'] else '无真条码（系统SKUID）',axis=1),
       '品牌':SUSP['品牌x'],'板块':SUSP['板块'],f'最像的{CN}在售商品':SUSP['命中门店商品'],'相似度':SUSP['相似度'],
       '售卖状态':SUSP['售卖状态'],'采购价(国贸参考)':SUSP['采购价n'],'国贸售价':SUSP['售价'],'全网总销量':SUSP['总销量'].astype(int),'动销门店数':SUSP['动销门店数'].astype(int),
       '执照类别':SUSP['执照类别'].replace('','—'),'人工确认结果（已有/未上）':''})
    CNT_LAYER={k:int((G['层']==k).sum()) for k in ['①真条码','②品牌+品名+规格','③相似度≥85','③疑似70–85','未上（<70）']}
    STATS=dict(**{f'{CN}售卖状态取值':SALE_VALS,f'{CN}已上架SKU':N_H,f'{CN}已上架商品':N_HSPU,f'{CN}已上架真条码SKU':int(H['真条码'].apply(bool).sum())},
      得库SKU=N_G,得库SPU=N_GSPU,得库SKUID顶替条码=int(G['SKU顶替条码'].sum()),得库真条码SKU=int(G['真条码'].apply(bool).sum()),层=CNT_LAYER,
      漏斗=F,候选SKU=len(C),候选SPU=int(CR.shape[0]),各板块候选SPU={k:int(v) for k,v in REC_ALL_SPU.items()},各板块推荐={b:int((REC['板块']==b).sum()) for b in BOARDS},
      推荐合计=len(REC),推荐中执照提醒=REC_LIC_N,推荐中执照提醒合计=int(sum(REC_LIC_N.values())),疑似=len(SUSP),执照提醒SKU=len(LIC),执照提醒SPU=int(LR.shape[0]),执照类别SPU=LR['执照类别'].value_counts().to_dict(),
      十三类排除=len(ex13),打假排除=len(exfk),汇总关联=G['汇总关联'].value_counts().to_dict())

    def write_xlsx(path):
        from openpyxl.styles import Font,Alignment,PatternFill
        expl=[('门店',f"{ST}，美团店铺ID {MT}"),('做法',f'{SH}「已上架」商品明细 × 得库货盘（国贸店导出）比对去重 → 挑出得库有、{CN}还没上的商品 → 分八板块推荐'),
          (f'{CN}商品口径',f"{SRCNAME}（美团后台导出，{len(X)} 行规格；第1行字段说明已剔除）。「售卖状态」取值：{'、'.join(f'{k} {v}' for k,v in SALE_VALS.items())}；无「已上架」取值，按「售卖中」＝已上架，共 {N_H} 个规格（{N_HSPU} 个商品名）。已下架 {len(HOFF)} 规格不算已有，只在推荐理由里标注「{CN}后台有已下架同款」"),
          ('得库货盘口径',f"国贸店得库系统导出「门店商品」{N_G} 个SKU（{N_GSPU} 个SPU）。其中 {STATS['得库SKUID顶替条码']} 个「商品条码」＝SKUID（系统顶替），不当条码比对；一格多条码的按逗号拆开"),
          ('去重①真条码',f"8–14位纯数字、且非SKUID顶替；与{CN}已上架真条码（{STATS[CN+'已上架真条码SKU']} 个规格有真条码）一致即判已有"),
          ('去重②标题清洗',"去掉【】[]（）()内的营销词及「进店必买/正品/小样/官方/新品/爆款」等修饰词；抽出品牌（得库品牌列＋多店汇总品牌列建词典）和规格容量（ml/g/片/只/支/包/条/抽/粒/袋/瓶/盒等，统一单位，「1个/1支」类不计）；品牌＋核心品名＋规格三者一致即判已有"),
          ('去重③相似度',"rapidfuzz 比对清洗后名称（fuzz.ratio；两边品牌一致时再用 jieba 分词 token_set_ratio 补一档，取 max(ratio, 0.5·ratio+0.5·token_set)）：≥85 判已有；70–85 进「"+SUSP_SHEET+"」；<70 判未上。保护规则：两边品牌都识别出且不同→记≤60；两边都有规格且不重合→记≤84（同系列不同容量进人工确认）"),
          ('候选筛选','只留得库「售卖」、有采购价、单品；剔除0元/福利/赠品/补差价等；毛利≤0 不剔除只标注（新品推荐毛利率门槛：暂不设门槛，仅显示）；剔除美团禁限售十三类；剔除打假高风险（打假资料包的不合格/禁用原料通告品牌：'+BAD_BRANDS.replace('|','、')+'；以及非卖品/试用装/小样/分装/免税/专柜尾货单卖）'),
          ('执照提醒（11-04 起口径）',OP.get('lic_desc') or '按 Suwa 11-04 03:27 指示：营业执照经营品类问题只做提醒，不做任何数据和推荐上的限制。涉及化妆品、电器、医疗器械、成人用品的商品，不在现执照经营范围内，上架前请确认执照或资质——照常进入候选、照常排序，八个板块全部出 Top 30；行内「执照提醒」列标 ⚠，「执照提醒清单」sheet 只汇总提醒'),
          ('医疗器械','三类医疗器械属美团禁限售十三类的（隐形眼镜/美瞳/护理液/延时套等），按十三类规则剔除；其余医疗器械只做执照提醒，上架前核备案/注册证号，如属三类按十三类不上'),
          ('洗护类提示','洗发水、沐浴露、牙膏等按现有看板口径归个护家清，法规上按化妆品管理，上架前请确认执照或资质（只提醒，行内备注已标）' if WASH_NOTE else '洗发水、沐浴露、牙膏等按现有看板口径归个护家清；本店执照经营范围已含「化妆品零售」，不另提醒'),
          ('排序',"每板块按综合分：多店汇总总销量35%＋动销门店数25%＋国贸月销量20%＋国贸毛利率20%（各项板块内百分位；新品要考虑毛利率，暂不设门槛，仅显示，不按毛利率筛选或排除）。多店汇总按 SKUID→真条码→名称+规格 关联。同一SPU只出一行（代表规格），注明另有几个规格"),
          ('板块','沿用现有新品推荐八板块：'+'、'.join(BOARDS)+'；归板块规则与 build_hh.py 一致（总部店内分类＋商品名称关键词）'),
          ('每板块条数',f'每板块取 Top {TOPN}（候选不足的全列）'),
          ('价格',f"{NPNOTE}；国贸售价为国贸店美团闪购渠道售价，非{CN}建议价"),
          ('限制',f"①{CN}导出无品牌列，品牌靠词典从标题识别，识别不到的只走条码和相似度；②标题差异大的同款可能漏判（判成未上），上架前请再搜一次{CN}后台；③疑似清单需人工确认；④月销量为国贸单店近30天，空值按0；⑤只做建议，未改任何线上设置")]
        with pd.ExcelWriter(path,engine='openpyxl') as w:
            pd.DataFrame(expl,columns=['项目','口径与限制']).to_excel(w,sheet_name='说明',index=False)
            RECt.to_excel(w,sheet_name='推荐汇总',index=False)
            SUSPt.to_excel(w,sheet_name=SUSP_SHEET,index=False)
            LICt.to_excel(w,sheet_name='执照提醒清单',index=False)
            st=[(f'{CN}已上架（售卖中）SKU',N_H),(f'{CN}已上架商品名（去重）',N_HSPU),('得库货盘 SKU',N_G),('得库货盘 SPU',N_GSPU),('得库 SKUID 顶替条码（不参与①）',STATS['得库SKUID顶替条码']),
                ('①真条码一致→排除',CNT_LAYER['①真条码']),('②品牌+核心品名+规格一致→排除',CNT_LAYER['②品牌+品名+规格']),('③相似度≥85→排除',CNT_LAYER['③相似度≥85']),
                ('③相似度70–85→疑似已有·人工确认（暂不推荐）',CNT_LAYER['③疑似70–85']),(f'③相似度<70→{CN}未上',CNT_LAYER['未上（<70）']),('—— 候选筛选漏斗 ——','')]+F+[
                ('最终候选 SPU（同款合并）',STATS['候选SPU'])]+[(f'  {b}：候选SPU／推荐条数',f"{STATS['各板块候选SPU'].get(b,0)}／{STATS['各板块推荐'][b]}") for b in BOARDS]+[
                ('推荐合计（条）',len(REC)),('推荐中带执照提醒（条）',STATS['推荐中执照提醒合计'])]+[(f'  {b}：推荐中带执照提醒',REC_LIC_N[b]) for b in BOARDS]+[('候选中涉及执照提醒 SKU／SPU（只提醒，不剔除）',f"{len(LIC)}／{LR.shape[0]}")]+[(f'  执照类别·{k}（SPU）',v) for k,v in STATS['执照类别SPU'].items()]+[
                ('多店汇总关联方式（SKU数）','；'.join(f'{k or "未关联"} {v}' for k,v in STATS['汇总关联'].items()))]
            pd.DataFrame(st,columns=['项目','数量']).to_excel(w,sheet_name='去重统计',index=False)
            for ws in w.book.worksheets:
                for col in ws.columns:
                    L=max((len(str(c.value)) if c.value is not None else 0) for c in col[:300]); ws.column_dimensions[col[0].column_letter].width=min(max(8,L*1.5),70)
                ws.freeze_panes='A2'
                for c in ws[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='1F3D2B')
            ws=w.book['说明']; ws.column_dimensions['B'].width=120
            for r in ws.iter_rows(min_row=2):
                for c in r: c.alignment=Alignment(wrap_text=True,vertical='top')
    from types import SimpleNamespace
    return SimpleNamespace(**{k:v for k,v in locals().items() if k!='SimpleNamespace'})

def write_all(ns):
    os.makedirs(ns.OUTD,exist_ok=True); ns.write_xlsx(ns.OUTX)
    json.dump(ns.STATS,open(ns.OUTJ,'w'),ensure_ascii=False,indent=1,default=str)

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser(description='门店新品推荐：已上架 × 得库货盘三层去重（WA04 5.9）。只读本地文件，不碰美团。')
    ap.add_argument('--store-full',required=True,help='美团门店全名，如 新罗印象美妆集合店（XX店）')
    ap.add_argument('--store-short',required=True,help='简称，如 XX店')
    ap.add_argument('--city',required=True,help='城市/门店短称，用于文案，如 XX店')
    ap.add_argument('--mt-id',required=True,help='美团门店 ID')
    ap.add_argument('--src',required=True,help='门店商品全量导出 xlsx（E8，第1行为字段说明）')
    ap.add_argument('--outd',required=True,help='输出目录（新品推荐/）')
    ap.add_argument('--date',required=True,help='YYYYMMDD')
    ap.add_argument('--deku',default=None,help='得库货盘 xlsx（默认小新提供的国贸店货盘）')
    ap.add_argument('--sumf',default=None,help='多店销售毛利汇总 xlsx')
    ap.add_argument('--topn',type=int,default=30)
    a=ap.parse_args()
    ns=run(a.store_full,a.store_short,a.city,a.mt_id,a.src,a.outd,a.date,a.deku,a.sumf,a.topn); write_all(ns)
    print(json.dumps(ns.STATS,ensure_ascii=False,indent=1,default=str))
