import os,time,cv2,numpy,re,tqdm
from functools import reduce,wraps
from fgoConst import PACKAGE_TO_REGION
from fgoFuse import fuse
from fgoLogging import getLogger,logMeta
from fgoMetadata import servantData,servantImg,classImg,materialImg,chapterImg,mapImg,questImg,ordealMapNodes,mapLandmarkImg
from fgoOcr import Ocr
from fgoSchedule import schedule
logger=getLogger('Detect')

class MapNotFoundError(RuntimeError):pass

IMG=type('IMG',(),{i[:-4].upper():(lambda x:(x[...,:3],x[...,3]))(cv2.imread(f'fgoImage/{i}',cv2.IMREAD_UNCHANGED))for i in os.listdir('fgoImage')if i.endswith('.png')})
for i in range(3):setattr(IMG,f'CHARGE{i}_SMALL',[cv2.resize(i,(0,0),fx=.77,fy=.77,interpolation=cv2.INTER_CUBIC)for i in getattr(IMG,f'CHARGE{i}')])
IMG.LISTBARINV=[i[::-1]for i in IMG.LISTBAR]
IMG_CN=type('IMG_CN',(IMG,),{i[:-4].upper():(lambda x:(x[...,:3],x[...,3]))(cv2.imread(f'fgoImage/cn/{i}',cv2.IMREAD_UNCHANGED))for i in os.listdir('fgoImage/cn')if i.endswith('.png')})
IMG_JP=type('IMG_JP',(IMG,),{i[:-4].upper():(lambda x:(x[...,:3],x[...,3]))(cv2.imread(f'fgoImage/jp/{i}',cv2.IMREAD_UNCHANGED))for i in os.listdir('fgoImage/jp')if i.endswith('.png')})
IMG_NA=type('IMG_NA',(IMG,),{i[:-4].upper():(lambda x:(x[...,:3],x[...,3]))(cv2.imread(f'fgoImage/na/{i}',cv2.IMREAD_UNCHANGED))for i in os.listdir('fgoImage/na')if i.endswith('.png')})
IMG_TW=type('IMG_TW',(IMG,),{i[:-4].upper():(lambda x:(x[...,:3],x[...,3]))(cv2.imread(f'fgoImage/tw/{i}',cv2.IMREAD_UNCHANGED))for i in os.listdir('fgoImage/tw')if i.endswith('.png')})
CLASS={100:classImg[1]}|{scale:[[cv2.resize(j,(0,0),fx=scale/100,fy=scale/100,interpolation=cv2.INTER_CUBIC)for j in i]for i in classImg[1]]for scale in(75,93,125)}
OCR=type('OCR',(),{i:Ocr(i)for i in tqdm.tqdm(['EN','ZHS','JA','ZHT'],leave=False)})
def coroutine(func):
    @wraps(func)
    def primer(*args,**kwargs):
        gen=func(*args,**kwargs)
        next(gen)
        return gen
    return primer
def validate(validator=lambda x:x):
    def wrapper(func):
        @wraps(func)
        def wrap(*args,**kwargs):
            assert validator(ans:=func(*args,**kwargs))
            return ans
        return wrap
    return wrapper
class XDetectBase(metaclass=logMeta(logger)):
    # The accuracy of each API here is designed to be 100% at 1280x720 resolution, if you find any mismatches, please submit an issue, with a screenshot saved via Detect.cache.save() or fuse.save().
    screenshot=None
    enemyGird=0
    tmpl=IMG
    ocr=OCR.EN
    def retryOnError(err=(TypeError,ValueError,IndexError,AssertionError)):
        def wrapper(func):
            @wraps(func)
            def wrap(self,*args,**kwargs):
                try:return func(self,*args,**kwargs)
                except err:pass
                logger.warning(f'Retry {getattr(func,"__qualname__",func)}({",".join(repr(i)for i in args)}{","if kwargs else""}{",".join("%s=%r"%i for i in kwargs.items())})')
                return wrap(type(self)(),*args,**kwargs)
            return wrap
        return wrapper
    def __init__(self):
        self.im=self.screenshot()
        self.time=time.time()
    def _crop(self,rect):return self.im[rect[1]:rect[3],rect[0]:rect[2]]
    def _loc(self,img,rect=(0,0,1280,720)):return cv2.minMaxLoc(cv2.matchTemplate(self._crop(rect),img[0],cv2.TM_SQDIFF_NORMED,mask=img[1]))
    def _compare(self,img,rect=(0,0,1280,720),threshold=.05):return threshold>self._loc(img,rect)[0]
    def _select(self,img,rect=(0,0,1280,720),threshold=.2):return(lambda x:numpy.argmin(x)if threshold>min(x)else None)([self._loc(i,rect)[0]for i in img])
    def _find(self,img,rect=(0,0,1280,720),threshold=.05):return(lambda loc:(rect[0]+loc[2][0]+(img[0].shape[1]>>1),rect[1]+loc[2][1]+(img[0].shape[0]>>1))if loc[0]<threshold else None)(self._loc(img,rect))
    def _ocrInt(self,rect):return OCR.EN.ocrInt(self._crop(rect))
    def _ocrText(self,rect):return self.ocr.ocrText(self._crop(rect))
    def _count(self,img,rect=(0,0,1280,720),threshold=.1):return cv2.connectedComponents((cv2.matchTemplate(self._crop(rect),img[0],cv2.TM_SQDIFF_NORMED,mask=img[1])<threshold).astype(numpy.uint8))[0]-1
    @staticmethod
    def _stack(origin,increment,critic):return numpy.vstack((origin,increment[cv2.minMaxLoc(cv2.matchTemplate(increment,origin[-critic:],cv2.TM_SQDIFF_NORMED))[2][1]+critic:]))
    @coroutine
    def _asyncImageChange(self,rect,threshold=.02):
        img=self._crop(rect)
        detect=yield None
        while True:
            tmp=detect._crop(rect)
            detect=yield threshold<cv2.matchTemplate(img,tmp,cv2.TM_SQDIFF_NORMED)[0][0]
            img=tmp
    @coroutine
    def _asyncValueChange(self,init):
        a=[init,(yield None)]
        p=0
        while True:
            a[p]=yield a[0]!=a[1]
            p^=1
    def _isListBegin(self,pos):return(lambda x:x[0]>.1 or pos[1]>x[2][1]-5)(self._loc(self.tmpl.LISTBARINV,(pos[0]-19,0,pos[0]+19,720)))
    def _isListEnd(self,pos):return(lambda x:x[0]>.1 or pos[1]<x[2][1]+30)(self._loc(self.tmpl.LISTBAR,(pos[0]-19,0,pos[0]+19,720)))
    def inject(self,img):
        self.im=img
        self.time=time.time()
        return self
    def save(self,name='Screenshot',rect=(0,0,1280,720),appendTime=True):return cv2.imwrite(name:=time.strftime(f'{name}{f"_%Y-%m-%d_%H.%M.%S.{round(self.time*1000)%1000:03}"if appendTime else""}.png',time.localtime(self.time)),self._crop(rect),[cv2.IMWRITE_PNG_COMPRESSION,9])and name
    def show(self):
        cv2.imshow('Screenshot - Press S to save',cv2.resize(self.im,(0,0),fx=.6,fy=.6))
        if cv2.waitKey()==ord('s'):self.save()
        cv2.destroyAllWindows()
    def setupEnemyGird(self):
        XDetectBase.enemyGird=2 if any(self._select(CLASS[75],(110+200*i,1,173+200*i,48))is not None for i in range(3))else 1 if False else 0
        return XDetectBase.enemyGird
    def setupLottery(self):XDetectBase._watchLottery=self._asyncImageChange((983,4,1037,34))
    def setupMailDone(self):XDetectBase._watchMailDone=self._asyncImageChange((202,104,252,124))
    def setupServantDead(self,friend=None):
        XDetectBase._watchServantPortrait=[self._asyncImageChange((130+318*i,426,197+318*i,494))for i in range(3)]
        XDetectBase._watchServantFriend=[self._asyncValueChange(self.isServantFriend(i)if friend is None else friend[i])for i in range(3)]
    def setupSummonHistory(self):XDetectBase._summonHistory=cv2.threshold(cv2.cvtColor(self._crop((147,157,1105,547)),cv2.COLOR_BGR2GRAY),128,255,cv2.THRESH_BINARY)[1]
    def setupWeeklyMission(self):XDetectBase._weeklyMission=self._crop((603,250,1092,710))
    def isAddFriend(self):return self._compare(self.tmpl.ADDFRIEND,(70,560,430,670))or self.locateFriendRequestEndButton()is not None
    def locateFriendRequestEndButton(self):
        text=re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((350,145,930,255))))).upper()
        if not any(label in text for label in('好友申请','好友申請','フレンド申請','FRIENDREQUEST')):
            return None
        rect=(100,560,520,670)
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text).upper()in{'结束','結束','終了','END','FINISH'}:
                center=numpy.mean(result.box,axis=0)
                return(int(center[0])+rect[0],int(center[1])+rect[1])
        return None
    def locateServantUpdateCloseButton(self):
        text=re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((350,230,930,420)))))
        if not any(label in text for label in('从者资料更新','從者資料更新')):
            return None
        rect=(220,510,620,620)
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text).upper()in{'关闭','關閉','閉じる','CLOSE'}:
                center=numpy.mean(result.box,axis=0)
                return(int(center[0])+rect[0],int(center[1])+rect[1])
        return None
    def locateInterludeUnlockCloseButton(self):
        text=re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((350,230,930,520)))))
        if not(
            any(label in text for label in('幕间物语','幕間物語'))
            and any(label in text for label in('已开放','已開放'))
        ):
            return None
        rect=(220,510,620,620)
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text).upper()in{'关闭','關閉','閉じる','CLOSE'}:
                center=numpy.mean(result.box,axis=0)
                return(int(center[0])+rect[0],int(center[1])+rect[1])
        return None
    def isLoading(self):
        # Ignore the bottom-right loading text and animated Fou on black transitions.
        if(
            numpy.max(cv2.cvtColor(self._crop((0,0,1150,650)),cv2.COLOR_BGR2GRAY))<=20
            and numpy.max(cv2.cvtColor(self._crop((0,650,880,720)),cv2.COLOR_BGR2GRAY))<=20
        ):
            return True
        footer=cv2.cvtColor(self._crop((0,520,1150,650)),cv2.COLOR_BGR2GRAY)
        if numpy.mean(footer>20)>=.01:
            return False
        text=re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((880,650,1120,710))))).upper()
        return text in{'加载中','加載中','LOADING','LOADING...','LOADING…'}
    def isApEmpty(self):return self._compare(self.tmpl.APEMPTY,(522,582,758,652))
    def isAutoFormationPrompt(self):
        try:text=''.join(self.ocr.ocrArea(self._crop((280,35,1000,140)))).upper()
        except(TypeError,ValueError,IndexError):return False
        return('AUTO'in text and('FORMATION'in text or'PARTY'in text))or('自动'in text and('编队'in text or'编成'in text))or('自動'in text and('編隊'in text or'編成'in text))
    def locateAutoFormationConfirmButton(self):
        rect=(720,540,1120,650)
        labels={'自动编成','自动编队','自動編成','自動編隊','AUTOFORMATION','AUTOPARTY'}
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text).upper()in labels:
                center=numpy.mean(result.box,axis=0)
                return(int(center[0])+rect[0],int(center[1])+rect[1])
        return None
    def locateFormationDecideButton(self):
        rect=(1060,620,1270,710)
        labels={'决定','決定','CONFIRM','DONE'}
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text).upper()in labels:
                center=numpy.mean(result.box,axis=0)
                return(int(center[0])+rect[0],int(center[1])+rect[1])
        return None
    def isBattleFormationRestriction(self):
        try:text=re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((450,70,850,340))))).upper()
        except(TypeError,ValueError,IndexError):return False
        return(
            '编制限制'in text
            or'编制条件'in text
            or'編制條件'in text
            or'编成限制'in text
            or'编成条件'in text
            or'編成制限'in text
            or'編成条件'in text
            or'編成條件'in text
            or('FORMATION'in text and('RESTRICTION'in text or'RESTRICT'in text or'CONDITION'in text))
        )
    def locateFormationRestrictionCloseButton(self):
        rect=(450,500,830,650)
        labels={'关闭','關閉','閉じる','CLOSE'}
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text).upper()in labels:
                center=numpy.mean(result.box,axis=0)
                return(int(center[0])+rect[0],int(center[1])+rect[1])
        return None
    def locateBattleWarningStartButton(self):
        modal=self._crop((450,220,850,420))
        button=self._crop((700,520,990,610))
        modalHsv=cv2.cvtColor(modal,cv2.COLOR_BGR2HSV)
        buttonHsv=cv2.cvtColor(button,cv2.COLOR_BGR2HSV)
        modalGray=numpy.mean(cv2.cvtColor(modal,cv2.COLOR_BGR2GRAY))
        buttonGray=numpy.mean(cv2.cvtColor(button,cv2.COLOR_BGR2GRAY))
        modalBlue=float(numpy.mean(modal[...,0])-numpy.mean(modal[...,2]))
        return(842,563)if 70<modalGray<180 and numpy.mean(modalHsv[...,1])>70 and modalBlue>40 and 110<buttonGray<230 and numpy.mean(buttonHsv[...,1])>25 else None
    def locateStorySkipConfirmButton(self):
        modal=self._crop((360,250,920,410))
        button=self._crop((690,520,980,610))
        modalHsv=cv2.cvtColor(modal,cv2.COLOR_BGR2HSV)
        buttonHsv=cv2.cvtColor(button,cv2.COLOR_BGR2HSV)
        modalGray=numpy.mean(cv2.cvtColor(modal,cv2.COLOR_BGR2GRAY))
        buttonGray=numpy.mean(cv2.cvtColor(button,cv2.COLOR_BGR2GRAY))
        modalBlue=float(numpy.mean(modal[...,0])-numpy.mean(modal[...,2]))
        if not(100<modalGray<190 and numpy.mean(modalHsv[...,1])>70 and modalBlue>50 and 110<buttonGray<230 and numpy.mean(buttonHsv[...,1])>25):
            return None
        text=''.join(self.ocr.ocrArea(modal)).upper()
        return(827,562)if any(word in text for word in('SKIP','跳过','跳過','スキップ','건너뛰'))else None
    def isBattleContinue(self):return self._compare(self.tmpl.BATTLECONTINUE,(704,530,976,618))
    def isBattleDefeated(self):return self._compare(self.tmpl.DEFEATED,(603,100,690,176))
    def isBattleFinished(self):return self._compare(self.tmpl.DROPITEM,(110,30,264,76))
    def isBattleFormation(self):return self._compare(self.tmpl.BATTLEBEGIN,(1070,632,1270,710))
    def isChooseFriend(self):return any(self._compare(i,(1180,160,1225,710))for i in(self.tmpl.CHOOSEFRIEND,self.tmpl.CHOOSEFRIENDEX))and not self.isBattleFormation()
    def isCardSealed(self):return[self._compare(self.tmpl.CHARASEALED,(76+257*i,479,225+257*i,533),.3)or any(self._compare(j,(44+257*i,492,68+257*i,528),.14)for j in(self.tmpl.CARDSEALEDARTS,self.tmpl.CARDSEALEDQUICK,self.tmpl.CARDSEALEDBUSTER))for i in range(5)]
    def isFpContinue(self):return self._compare(self.tmpl.FPCONTINUE,(646,639,883,707))
    def isFpSummon(self):return self._compare(self.tmpl.FPSUMMON,(643,20,812,67))
    def isFriendListEnd(self):return self._isListEnd((1255,709))
    def isHouguReady(self,that=None):return(lambda that:[not any(that._compare(j,(313+231*i,172,515+231*i,258),.52)for j in(self.tmpl.HOUGUSEALED,self.tmpl.CHARASEALED))and(numpy.mean(self._crop((144+319*i,679,156+319*i,684)))>55 or numpy.mean(that._crop((144+319*i,679,156+319*i,684)))>55)for i in range(3)])((time.sleep(.15),type(self)())[1]if that is None else that)
    def isLotteryContinue(self):return self._watchLottery.send(self)
    def isMailDone(self):return self._watchMailDone.send(self)
    def isMainInterface(self):return self._compare(self.tmpl.MENU,(1104,613,1267,676))
    def isCadpaLogo(self):return self._compare(self.tmpl.CADPA16,(1170,0,1275,130),.15)
    def isCloseNotice(self):return self._compare(self.tmpl.CLOSENOTICE,(1180,0,1280,80),.10)
    def locateCloseNotice(self):return self._find(self.tmpl.CLOSENOTICE,(1180,0,1280,80),.10)
    def isMailListEnd(self):return self._isListEnd((937,679))
    def isNetworkError(self):return self._compare(self.tmpl.NETWORKERROR,(703,529,974,597))
    def isNoFriend(self):return self._compare(self.tmpl.NOFRIEND,(245,362,274,392))
    def isQuestFreeContains(self,chapter):return self._compare((questImg[chapter],None),(1075,115,1111,575))
    def isQuestFreeFirst(self,chapter):return self._compare((questImg[chapter],None),(1075,115,1111,270))
    def locateQuestName(self,name):
        rect=(760,90,1060,600)
        expected=re.sub(r'\s+','',name)
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text)!=expected:continue
            pos=numpy.mean(result.box,axis=0)
            if 0<=pos[0]<rect[2]-rect[0]and 0<=pos[1]<rect[3]-rect[1]:
                return(rect[0]+int(pos[0]),rect[1]+int(pos[1]))
        return None
    def _locateInterludeLabel(self,labels,rect):
        for result in self.ocr.detect_and_ocr(self._crop(rect)):
            if re.sub(r'\s+','',result.text)in labels:
                center=numpy.mean(result.box,axis=0)
                return(int(center[0])+rect[0],int(center[1])+rect[1])
        return None
    def isInterludeList(self):
        return '幕间物语'in re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((960,0,1280,85)))))
    def isRankUpList(self):
        return '强化任务'in re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((960,0,1280,85)))))
    def locateInterludeEntrance(self):
        return self._locateInterludeLabel({'幕间物语','迦勒底之门'},(650,95,1210,590))
    def locateRankUpEntrance(self):
        return self._locateInterludeLabel({'强化任务','迦勒底之门'},(650,95,1210,590))
    def locateInterludeReturn(self):
        return self._locateInterludeLabel({'前往幕间物语','返回幕间','返回幕间物语'},(0,80,220,190))
    def locateInterludeStart(self):
        text=re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((350,200,930,520)))))
        if '是否开始关卡'in text:
            labels={'开始'}
        elif '该任务没有战斗'in text and'是否开始任务'in text:
            labels={'任务开始'}
        elif '是否现在开始挑战关卡'in text and all(label in text for label in('败北','剧情','推进')):
            labels={'开始'}
        else:
            return None
        return self._locateInterludeLabel(labels,(700,510,990,610))
    def isInterludeListEnd(self):return self._isListEnd((1258,584))
    def getInterludeEntries(self):
        return self._getServantQuestEntries(self.tmpl.INTERLUDELABEL)
    def getRankUpEntries(self):
        return self._getServantQuestEntries(self.tmpl.RANKUPLABEL,False)
    def _getServantQuestEntries(self,label,story_stages=True):
        """Recognize quest rows, excluding dim locked rows and completed rewards."""
        rect=(775,95,946,590)
        scores=cv2.matchTemplate(self._crop(rect),label[0],cv2.TM_SQDIFF_NORMED,mask=label[1])
        count,_,stats,_=cv2.connectedComponentsWithStats((scores<.02).astype(numpy.uint8))
        anchors=[]
        for stat in stats[1:count]:
            top,height=int(stat[1]),int(stat[3])
            y=rect[1]+top+int(numpy.argmin(scores[top:top+height]))+9
            anchors.append((y,False))
        if story_stages:
            for result in self.ocr.detect_and_ocr(self._crop((775,95,1120,590))):
                if re.sub(r'\s+','',result.text)in{'前往故事的舞台','前往故事舞台'}:
                    anchors.append((95+int(numpy.mean(result.box,axis=0)[1]),True))
        entries=[]
        for y,stage in sorted(anchors):
            title_y=y-(68 if stage else 28)
            if title_y<110 or y+(25 if stage else 55)>590:
                continue
            title_rect=(775,title_y-16,1110,title_y+16)
            if numpy.mean(self._crop(title_rect))<95:
                continue
            name=re.sub(r'\s+','',self._ocrText(title_rect))
            if not name:
                raise ValueError('Servant quest row title could not be read')
            status=[re.sub(r'[\s-]+','',text)for text in self.ocr.ocrArea(self._crop((775,title_y+18,1200,min(590,y+70))))]
            if any(text in{'已获取','完成','已完成'}or any(label in text for label in('后开放','后解锁','未开放','未解锁'))for text in status):
                continue
            progress=''
            if not stage:
                arrows=self._crop((900,y+20,1030,y+58)).astype(numpy.int16)
                progress=str(int(numpy.mean(arrows[...,0]-arrows[...,2]>30)*20))
            entries.append({'name':name,'stage':stage,'target':(950,y),'progress':progress})
        return entries
    def locateForcedSupport(self):
        rows=((150,190,1140,250),(150,375,1140,435),(150,555,1140,615))
        texts=[re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop(rect))))for rect in rows]
        if ('客将从者'in texts[0]or'客將從者'in texts[0])and not any(texts[1:]):
            return(845,203)
        return None
    def isQuestListBegin(self):return self._isListBegin((1258,95))
    def isServantDead(self,pos,friend=None):return any((self._watchServantPortrait[pos].send(self),self._watchServantFriend[pos].send(self.isServantFriend(pos)if friend is None else friend)))
    def isServantFriend(self,pos):return self._compare(self.tmpl.SUPPORT,(187+318*pos,394,225+318*pos,412))
    def isSkillCastFailed(self):return self._compare(self.tmpl.SKILLERROR,(504,528,776,597))
    def isSkillNone(self):return self._compare(self.tmpl.CROSS,(1070,45,1105,79))or self._compare(self.tmpl.CROSS,(1093,164,1126,196))
    def isSkillReady(self,i,j):return not self._compare(self.tmpl.STILL,(35+318*i+88*j,598,55+318*i+88*j,618),.2)
    def getMasterSkillDialog(self):
        if re.sub(r'\s+','',''.join(self.ocr.ocrArea(self._crop((540,157,715,203)))))!='技能使用':
            return None
        name=self._ocrText((310,228,720,270))
        name=re.split(r'等级|等級|[Ll][Vv]\.?',name)[0].strip()
        return {'name':name,'cooldown':self._ocrInt((1004,232,1059,270))}
    def isStorySkip(self):
        if self._compare(self.tmpl.STORYSKIP,(1110,0,1280,90),.08):return True
        try:
            crop=self._crop((1110,0,1280,90))
            text=(self.ocr.ocrText(crop)+'|'.join(self.ocr.ocrArea(crop))).upper()
        except(TypeError,ValueError,IndexError):return False
        return 'SKIP'in text or'跳过'in text or'跳過'in text or'过'in text or'過'in text
    def isSpecialDropRainbowBox(self):return self._compare(self.tmpl.RAINBOW,(957,2,990,40),.1)
    def isSpecialDropSuspended(self):return self._compare(self.tmpl.CLOSE,(6,14,28,68))
    def isSummonHistoryListEnd(self):return self._isListEnd((1142,552))
    def isSynthesisBegin(self):return self._compare(self.tmpl.SYNTHESIS,(16,12,112,73))
    def isSynthesisFinished(self):return self._compare(self.tmpl.DECIDEDISABLED,(1035,625,1275,711))
    def isTerminal(self):return numpy.mean(self._crop((111,571,162,610)))<100
    def isOrdealEarth(self):return re.sub(r'[^A-Z]','',OCR.EN.ocrText(self._crop((1020,0,1280,65))).upper())=='ORDEALCALL'
    def isTurnBegin(self):return self._compare(self.tmpl.ATTACK,(1155,635,1210,682))
    def isWeeklyMission(self):return numpy.min(cv2.matchTemplate(servantImg[1][1][3][0],cv2.resize(self._crop((296,117,421,210)),(0,0),fx=.555,fy=.555,interpolation=cv2.INTER_CUBIC),cv2.TM_SQDIFF_NORMED))<.1
    def isWeeklyMissionListEnd(self):return self._isListEnd((1261,614))
    @retryOnError()
    def getCardColor(self):return[+self._select((self.tmpl.ARTS,self.tmpl.QUICK,self.tmpl.BUSTER),(80+257*i,537,131+257*i,581))for i in range(5)]
    def getCardCriticalRate(self):return[(lambda x:0 if x is None else x+1)(self._select((self.tmpl.CRITICAL1,self.tmpl.CRITICAL2,self.tmpl.CRITICAL3,self.tmpl.CRITICAL4,self.tmpl.CRITICAL5,self.tmpl.CRITICAL6,self.tmpl.CRITICAL7,self.tmpl.CRITICAL8,self.tmpl.CRITICAL9,self.tmpl.CRITICAL0),(76+257*i,350,113+257*i,405),.06))for i in range(5)]
    def getCardGroup(self):
        universe={0,1,2,3,4}
        result=[-1]*5
        index=0
        while universe:
            group=(lambda item:{item}|{i for i in universe if self._loc((self._crop((113+257*i,460,144+257*i,472)),None),(106+257*item,440,150+257*item,492))[0]<.025})(universe.pop())
            for i in group:result[i]=index
            index+=1
            universe-=group
        return result
    def getCardResist(self):return[{0:1,1:2}.get(self._select((self.tmpl.WEAK,self.tmpl.RESIST),(180+257*i,318,226+257*i,417)if i<5 else(-695+232*i,54,-649+232*i,117)),0)for i in range(8)]
    def getCardServant(self,hint):return(lambda target:[(lambda img:min((numpy.min(cv2.matchTemplate(img,i[0],cv2.TM_SQDIFF_NORMED,mask=i[1])),no)for no,card in target for i in card)[1])(self._crop((76+257*i,431,184+257*i,498)))for i in range(5)])([(i,servantImg[i][0])for i in hint])
    def getEnemyHp(self,pos):
        if self.enemyGird==0:return 0 if pos>2 else self._ocrInt((100+250*pos,40,222+250*pos,65))
        if self.enemyGird==2:return self._ocrInt((190+pos%3*200-pos//3*100,28+pos//3*99,287+pos%3*200-pos//3*100,53+pos//3*99))
    def getEnemyNp(self,pos):
        if self.enemyGird==0:return(0,0)if pos>2 else(lambda count:(lambda c2:(c2,c2)if c2 else(lambda c0,c1:(c1,c0+c1))(count(self.tmpl.CHARGE0),count(self.tmpl.CHARGE1),))(count(self.tmpl.CHARGE2)))(lambda img:self._count(img,(160+250*pos,67,250+250*pos,88)))
        if self.enemyGird==2:return(lambda count:(lambda c2:(c2,c2)if c2 else(lambda c0,c1:(c1,c0+c1))(count(self.tmpl.CHARGE0_SMALL),count(self.tmpl.CHARGE1_SMALL),))(count(self.tmpl.CHARGE2_SMALL)))(lambda img:self._count(img,(231+pos%3*200-pos//3*100,49+pos//3*99,311+pos%3*200-pos//3*100,72+pos//3*99)))
    def getFieldServant(self,pos):return(lambda img,cls:min((numpy.min(cv2.matchTemplate(img,i[0],cv2.TM_SQDIFF_NORMED,mask=i[1])),no)for no,(_,portrait,_)in servantImg.items()if servantData[no][0]==cls[0]for i in portrait)[1]if cls else 0)(self._crop((120+318*pos,421,207+318*pos,490)),self.getFieldServantClassRank(pos))
    def getFieldServantClassRank(self,pos):return(lambda x:x if x is None else classImg[0][x])(self._select(CLASS[125],(13+318*pos,618,117+318*pos,702)))
    def getFieldServantHp(self,pos):return self._ocrInt((200+317*pos,620,293+317*pos,644))
    def getFieldServantNp(self,pos):return self._ocrInt((220+317*pos,655,271+317*pos,680))
    def getMaterial(self):return(lambda x:{materialImg[i][0]:x.count(i)for i in set(x)-{None}})([self._select(((i[1],None)for i in materialImg),(176+i%7*137,110+i//7*142,253+i%7*137,187+i//7*142),.02)for i in range(1,21)])
    def getSkillTargetCount(self):return(lambda x:numpy.bincount(numpy.diff(x))[1]+x[0])(cv2.dilate(numpy.max(cv2.threshold(numpy.max(self._crop((306,320,973,547)),axis=2),67,1,cv2.THRESH_BINARY)[1],axis=0).reshape(1,-1),numpy.ones((1,66),numpy.uint8)).ravel())if self._compare(self.tmpl.CROSS,(980,0,1280,300))else 0
    @retryOnError()
    @validate()
    def getStage(self):return self._ocrInt((884,14,902,37))
    @retryOnError()
    @validate()
    def getStageTotal(self):return self._ocrInt((912,13,932,38))
    def getSummonHistory(self):XDetectBase._summonHistory=self._stack(XDetectBase._summonHistory,cv2.threshold(cv2.cvtColor(self._crop((147,157,1105,547)),cv2.COLOR_BGR2GRAY),128,255,cv2.THRESH_BINARY)[1],80)
    @classmethod
    def getSummonHistoryCount(cls):return cls.__new__(cls).inject(XDetectBase._summonHistory)._count((cls.tmpl.SUMMONHISTORY[0][...,0],cls.tmpl.SUMMONHISTORY[1]),(28,0,60,XDetectBase._summonHistory.shape[0]),.7)
    def getTeamIndex(self):return self._loc(self.tmpl.TEAMINDEX,(452,34,828,62))[2][0]//25
    # getTeam* series except getTeamIndex APIs are not used now
    def getTeamServantCard(self):return[reduce(lambda x,y:x<<1|y,(numpy.argmax(self.im[526,150+200*i+15*(i>2)+21*j])==0 for j in range(3)))for i in range(6)]
    def getTeamServantClassRank(self):return[(lambda x:x if x is None else classImg[0][x])(self._select(CLASS[100],(30+200*i+15*(i>2),133,115+200*i+15*(i>2),203)))for i in range(6)]
    def getWeeklyMission(self):XDetectBase._weeklyMission=self._stack(XDetectBase._weeklyMission,self._crop((603,250,1092,710)),157)
    def findChapter(self,chapter):return self._find((chapterImg[chapter],None),(640,90,1230,600))
    def findFriend(self,img):return self._find(img,(13,166,1233,720),.04)
    def findMail(self,img):return self._find(img,(73,166,920,720),.017)
    def findNextMarker(self,rect=(0,0,1280,720)):return self._find(self.tmpl.NEXTMARKER,rect,.13)
    def isMapQuestLabelVisible(self,names):
        labels={re.sub(r'\s+','',text)for text in self.ocr.ocrArea(self._crop((200,100,1080,600)))}
        return bool(labels.intersection(re.sub(r'\s+','',name)for name in names))
    def findMapCamera(self,chapter):
        if chapter in((5,2),(5,3),(5,4))and self.isOrdealEarth():
            raise RuntimeError(f'Chapter {chapter} is still on white Earth, not its quest map')
        score,_,pos,_=cv2.minMaxLoc(cv2.matchTemplate(mapImg[chapter],cv2.resize(self._crop((200,200,1080,520)),(0,0),fx=.3,fy=.3,interpolation=cv2.INTER_CUBIC),cv2.TM_SQDIFF_NORMED))
        if chapter in((5,2),(5,3),(5,4)):
            # Animated scenery can give a plausible but displaced background match.
            matches=[]
            rect=(200,100,1080,600)
            for name,img in mapLandmarkImg.items():
                if name[:2]!=chapter:continue
                confidence,_,location,_=self._loc(img,rect)
                if confidence<.22:
                    x,y=location
                    patch=self._crop((rect[0]+x,rect[1]+y,rect[0]+x+img[0].shape[1],rect[1]+y+img[0].shape[0]))
                    mask=img[1]>192
                    if not numpy.any(mask):continue
                    reference=img[0][mask].astype(numpy.float32)
                    observed=patch[mask].astype(numpy.float32)
                    reference-=reference.mean(axis=0)
                    observed-=observed.mean(axis=0)
                    norm=numpy.sqrt(numpy.sum(reference*reference)*numpy.sum(observed*observed))
                    if norm==0 or numpy.sum(reference*observed)<.7*norm:continue
                    center=numpy.asarray(location)+(rect[0]+img[0].shape[1]/2,rect[1]+img[0].shape[0]/2)
                    camera=numpy.asarray(ordealMapNodes[chapter[1]][name[2]])*1.25+(640,320)-center
                    matches.append((confidence,camera))
            if matches:
                matches.sort(key=lambda item:item[0])
                confidence,camera=matches[0]
                if any(other<confidence+.02 and numpy.linalg.norm(coord-camera)>20 for other,coord in matches[1:]):
                    raise RuntimeError(f'Ambiguous free-quest landmarks for chapter {chapter}')
                return camera
            if score>.15:
                raise MapNotFoundError(f'Cannot locate chapter {chapter} on its free-quest map (score={score:.3f})')
        return numpy.asarray(pos)/.3+(440,160)
    @classmethod
    def saveSummonHistory(cls):return(lambda c:(lambda img:(c,cls.__new__(cls).inject(img).save(f'SummonHistory({c})',(0,0,*img.shape[::-1]))))(numpy.vstack((cv2.putText(numpy.zeros((36,XDetectBase._summonHistory.shape[1]),numpy.uint8),f'SummonHistory({c}) generated by FGO-py',(8,26),cv2.FONT_HERSHEY_DUPLEX,0.85,255,2,cv2.LINE_4),XDetectBase._summonHistory[:numpy.flatnonzero(numpy.max(XDetectBase._summonHistory,axis=1))[-1]+2]))))(cls.getSummonHistoryCount())
    def isGameAnnounce(self):raise NotImplementedError
    def isGameLaunch(self):raise NotImplementedError
    def isInCampaign(self):raise NotImplementedError
    def getEnemyHpGauge(self):raise NotImplementedError
    def getTeamMaster(self):raise NotImplementedError
    def getTeamServant(self):raise NotImplementedError
    def getTeamServantAtk(self):raise NotImplementedError
    def getTeamServantCost(self):raise NotImplementedError
    def getTeamServantHouguLv(self):raise NotImplementedError
    def getTeamServantRank(self):raise NotImplementedError
    def getTeamServantSkillLv(self):raise NotImplementedError
class XDetectCN(XDetectBase):
    tmpl=IMG_CN
    ocr=OCR.ZHS
    def isResourceUpdateDialog(self):return self._compare(self.tmpl.UPDATEBEGIN,(680,510,1010,620),.05)
    def locateResourceUpdateBegin(self):return self._find(self.tmpl.UPDATEBEGIN,(680,510,1010,620),.05)
    def isPopupCloseButton(self):return self._compare(self.tmpl.POPUPCLOSE,(450,500,830,630),.05)
    def locatePopupCloseButton(self):return self._find(self.tmpl.POPUPCLOSE,(450,500,830,630),.05)
    def isPopupCancelButton(self):return self._compare(self.tmpl.POPUPCANCEL,(250,500,630,630),.05)
    def locatePopupCancelButton(self):return self._find(self.tmpl.POPUPCANCEL,(250,500,630,630),.05)
    @classmethod
    def saveWeeklyMission(cls):
        result=[]
        mission=''
        for i in(i for i in cls.ocr.ocrArea(cls._weeklyMission)if'完成'not in i and'进行'not in i and'获得'not in i and'举办'not in i):
            if mission and i[0].isdigit():
                if'『'in mission and(count:=(lambda x:int(x[1])-int(x[0]))(i.split('/')if'/'in i else(i[:len(i)>>1],i[len(i)+1>>1:]))):result.append((re.findall('『(.*?)』',mission),'从者'not in mission,count))
                mission=''
            else:mission+=i
        return result
class XDetectJP(XDetectBase):
    tmpl=IMG_JP
    ocr=OCR.JA
class XDetectNA(XDetectBase):
    tmpl=IMG_NA
    ocr=OCR.EN
    def isHouguReady(self,that=None):return(lambda that:[not any(that._compare(j,(313+231*i,194,515+231*i,270),.52)for j in(self.tmpl.HOUGUSEALED,self.tmpl.CHARASEALED))and(numpy.mean(self._crop((144+319*i,679,156+319*i,684)))>55 or numpy.mean(that._crop((144+319*i,679,156+319*i,684)))>55)for i in range(3)])((time.sleep(.15),type(self)())[1]if that is None else that)
    def isSkillReady(self,i,j):return not self._compare(self.tmpl.STILL,(41+318*i+88*j,607,74+318*i+88*j,614),.6)
class XDetectTW(XDetectBase):
    tmpl=IMG_TW
    ocr=OCR.ZHT
    def isHouguReady(self,that=None):return(lambda that:[not any(that._compare(j,(313+231*i,194,515+231*i,270),.52)for j in(self.tmpl.HOUGUSEALED,self.tmpl.CHARASEALED))and(numpy.mean(self._crop((144+319*i,679,156+319*i,684)))>55 or numpy.mean(that._crop((144+319*i,679,156+319*i,684)))>55)for i in range(3)])((time.sleep(.15),type(self)())[1]if that is None else that)
class DetectBase(XDetectBase):
    def __init__(self,anteLatency=.1,postLatency=0):
        schedule.sleep(anteLatency)
        super().__init__()
        fuse.increase()
        schedule.sleep(postLatency)
    def _compare(self,*args,**kwargs):return super()._compare(*args,**kwargs)and fuse.reset(self)
    def _find(self,*args,**kwargs):
        if(t:=super()._find(*args,**kwargs))is not None:fuse.reset(self)
        return t
    @coroutine
    def _asyncImageChange(self,*args,**kwargs):
        inner=super()._asyncImageChange(*args,**kwargs)
        p=yield None
        while True:
            if t:=inner.send(p):fuse.reset(self)
            p=yield t
class DetectCN(DetectBase,XDetectCN):pass # mro: DetectCN->DetectBase->XDetectCN->XDetectBase->object
class DetectJP(DetectBase,XDetectJP):pass
class DetectNA(DetectBase,XDetectNA):pass
class DetectTW(DetectBase,XDetectTW):pass
class XDetect:
    provider={'CN':XDetectCN,'JP':XDetectJP,'NA':XDetectNA,'TW':XDetectTW}
    region=''
    cache=None
    def __new__(cls,*args,**kwargs):
        if cls.region:cls.cache=cls.provider[cls.region](*args,**kwargs)
        else:cls.cache=XDetectBase(*args,**kwargs)
        return cls.cache
class Detect(XDetect):provider={'CN':DetectCN,'JP':DetectJP,'NA':DetectNA,'TW':DetectTW}
def setup(device):
    XDetectBase.screenshot=device.screenshot
    if not hasattr(device,'package'):return
    XDetect.region=PACKAGE_TO_REGION.get(device.package,'CN')
    logger.warning(f'Package: {device.package}, Region: {XDetect.region}')
