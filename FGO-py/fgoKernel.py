# Stars  Cosmos Gods  Animus    Antrum       Unbirth    Anima Animusphere
# 星の形.宙の形.神の形.我の形.天体は空洞なり.空洞は虚空なり.虚空には神ありき.
# 地を照らし,空に在り,天上の座標を示せ.
# カルディアの灯よ.
# どうか今一度,旅人の標とならん事を.
# ここで,Bgo運営の敗北を宣言する!
# .        OO---O---O-o\
# .       // \ / \ / \ \\
# .      OO   O   O   O \\
# .     // \   \ /   / \ \\
# .    oO---O---O---O---O-Oo
# .     \\ /   / \   \ / //
# .      \O   O   O   O //
# .       \\ / \ / \ / //
# .        oO---O---Oo-O
# .             ^^
# .  Grand Order/Anima Animusphere
# .     冠位指定/人理保障天球
'Full-automatic FGO Script'
from fgoConst import VERSION
__version__=VERSION
__author__='hgjazhgj'
import logging,numpy,pulp,random,re,time,threading
import fgoDevice
import fgoMasterSkill
from itertools import permutations
from functools import wraps
from fgoDetect import Detect,XDetect
from fgoFuse import fuse
from fgoImageListener import ImageListener
from fgoLogging import getLogger,logit
from fgoMetadata import servantData,missionMat,missionTag,missionQuest
from fgoReishift import reishift
from fgoSchedule import ScriptStop,schedule
logger=getLogger('Kernel')

friendImg=ImageListener('fgoImage/friend/')
mailImg=ImageListener('fgoImage/mail/')
mutex=threading.Lock()
def serialize(lock):
    def decorator(func):
        @wraps(func)
        def wrapper(*args,**kwargs):
            with lock:return func(*args,**kwargs)
        return wrapper
    return decorator
def guardian():
    logger=logging.getLogger('Guardian')
    prev=None
    while True:
        while XDetect.cache is prev:time.sleep(3)
        if XDetect.cache.isNetworkError():
            logger.warning('Reconnecting')
            fgoDevice.device.press('K')
        prev=XDetect.cache
threading.Thread(target=guardian,daemon=True,name='Guardian').start()
class Farming:
    def __init__(self):
        self.logger=getLogger('Farming')
        self.stop=False
    def __call__(self):
        time.sleep(100)
        while not self.stop:
            if not fgoDevice.device.available:continue
            time.sleep(self.run()+30)
    @serialize(mutex)
    def run(self):
        from fgoFarming import farming
        try:
            return farming()
        except Exception as e:
            logger.exception(e)
            return 0
farming=Farming()
threading.Thread(target=farming,daemon=True,name='Farming').start()
def setup():
    raise NotImplementedError
    if not fgoDevice.device.isInGame():
        fgoDevice.device.launch()
        while not Detect(1).isGameLaunch():pass
        while not Detect(1).isGameAnnounce():fgoDevice.device.press('\xBB')
        fgoDevice.device.press('\x08')
    elif False:...

def launchGame(timeout_s=300,on_progress=None):
    """Launch FGO via ldconsole and drive it from any pre-login screen to the main interface.

    Handled states:
      - Emulator home screen / other app: launched via `ldconsole runapp`.
      - CADPA license splash: tap safe center to advance.
      - Login "点击屏幕" screen: tap safe center to advance.
      - CN resource-update dialog: tap "开始更新资料" and wait.
      - Post-login announcement popups: tap the top-right X.
      - CN modal popups with bottom "关闭" or "取消" button: close and continue.
      - Main interface (MENU icon): DONE.

    Args:
        timeout_s: max wall-clock seconds to wait for the main interface.
        on_progress: optional callable(state:str) invoked at each state change,
            with values like "launching", "cadpa", "update", "notice", "popup", "main", "waiting".

    Raises:
        TimeoutError: if the main interface is not reached within timeout_s.
    """
    _notify=on_progress if callable(on_progress)else lambda _:None
    # Kick off the app via ldconsole. When the device is an LDPlayerDevice it exposes
    # ._console (LDConsole wrapper) and ._index + .package; use them directly.
    dev=getattr(fgoDevice.device,'I',None)
    if dev is not None and hasattr(dev,'_console')and hasattr(dev,'_index'):
        package=getattr(dev,'package','com.bilibili.fatego')
        logger.info(f'Launching FGO app {package} on ldplayer:{dev._index}')
        try:dev._console.launch_app(dev._index,package)
        except Exception as e:logger.warning(f'ldconsole launch_app failed: {e}')
    else:
        logger.warning('launchGame: no LDPlayer device wired up; relying on FGO being already open')
    _notify('launching')
    deadline=time.time()+timeout_s
    last_state=None
    while time.time()<deadline:
        schedule.checkStop()
        d=Detect()
        if d.isCloseNotice():
            pos=d.locateCloseNotice()
            if pos:
                logger.info(f'launchGame: dismissing notice at {pos}')
                fgoDevice.device.touch(pos)
            if last_state!='notice':_notify('notice');last_state='notice'
        elif getattr(d,'isResourceUpdateDialog',lambda:False)():
            pos=d.locateResourceUpdateBegin()
            if pos:
                logger.info(f'launchGame: starting resource update at {pos}')
                fgoDevice.device.touch(pos)
            deadline=max(deadline,time.time()+600)
            if last_state!='update':_notify('update');last_state='update'
        elif getattr(d,'isPopupCloseButton',lambda:False)():
            pos=d.locatePopupCloseButton()
            if pos:
                logger.info(f'launchGame: closing popup at {pos}')
                fgoDevice.device.touch(pos)
            if last_state!='popup':_notify('popup');last_state='popup'
        elif getattr(d,'isPopupCancelButton',lambda:False)():
            pos=d.locatePopupCancelButton()
            if pos:
                logger.info(f'launchGame: cancelling popup at {pos}')
                fgoDevice.device.touch(pos)
            if last_state!='popup':_notify('popup');last_state='popup'
        elif d.isMainInterface():
            _notify('main')
            logger.info('launchGame: reached main interface')
            return
        elif d.isCadpaLogo():
            logger.debug('launchGame: CADPA splash, tapping safe left-middle')
            fgoDevice.device.touch((20,360))
            if last_state!='cadpa':_notify('cadpa');last_state='cadpa'
        else:
            logger.debug('launchGame: unknown screen, tapping safe left-middle')
            fgoDevice.device.touch((20,360))
            if last_state!='waiting':_notify('waiting');last_state='waiting'
        schedule.sleep(2.0)
    raise TimeoutError(f'launchGame: did not reach main interface within {timeout_s}s')

@serialize(mutex)
def fpSummon():
    while fuse.value<30:
        if Detect().isFpContinue():fgoDevice.device.perform('MK',(600,2700))
        fgoDevice.device.press('\x08')
@serialize(mutex)
def lottery():
    Detect().setupLottery()
    count=0
    while(count:=0 if Detect().isLotteryContinue()else count+1)<5:
        for _ in range(random.randint(10,100)):fgoDevice.device.press('2')
# @serialize(mutex)
# def mining():
#     while fuse.value<30:
#         if Detect().isMining():fgoDevice.device.perform('K',(300,))
#         fgoDevice.device.perform('9Z',(300,300))
@serialize(mutex)
def mail():
    assert mailImg.flush()
    Detect().setupMailDone()
    while True:
        while any((pos:=Detect.cache.findMail(i[1]))and(fgoDevice.device.touch(pos),True)[-1]for i in mailImg.items()):
            while not Detect().isMailDone():pass
        fgoDevice.device.swipe((400,600),(400,200))
        if Detect().isMailListEnd():break
@serialize(mutex)
def synthesis():
    while True:
        fgoDevice.device.perform('8',(1000,))
        for i,j in((i,j)for i in range(4)for j in range(7)):fgoDevice.device.touch((133+133*j,253+142*i),100)
        if Detect().isSynthesisFinished():break
        fgoDevice.device.perform('  KK\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB\xBB',(800,300,300,1000,150,150,150,150,150,150,150,150,150,150,150,150,150,150,150))
        while not Detect().isSynthesisBegin():fgoDevice.device.press('\xBB')
@serialize(mutex)
def dailyFpSummon():
    while not Detect(0,1).isMainInterface():pass
    fgoDevice.device.perform(' Z',(500,2000))
    while not Detect(.5).isMainInterface():pass
    while not Detect(1.5).isFpSummon():fgoDevice.device.press('\xBC')
    fgoDevice.device.perform('JJ',(800,3000))
    while not Detect(.5).isFpContinue():fgoDevice.device.press(' ')
    fgoDevice.device.perform('\x67\x67',(1200,5000))
@serialize(mutex)
def summonHistory():
    Detect().setupSummonHistory()
    while not Detect.cache.isSummonHistoryListEnd():
        fgoDevice.device.swipe((930,500),(930,200))
        Detect(.4).getSummonHistory()
    return{'type':'SummonHistory'}|dict(zip(('value','file'),Detect.cache.saveSummonHistory()))
@serialize(mutex)
def bench(times=20,touch=True,screenshot=True):
    if not(touch or screenshot):touch=screenshot=True
    screenshotBench=[]
    for _ in range(times*screenshot):
        begin=time.time()
        fgoDevice.device.screenshot()
        screenshotBench.append(time.time()-begin)
    touchBench=[]
    for _ in range(times*touch):
        begin=time.time()
        fgoDevice.device.press('\xBB')
        touchBench.append(time.time()-begin)
    return{
        'type':'Bench',
        'touch':(sum(touchBench)-max(touchBench)-min(touchBench))*1000/(times-2)if touch else None,
        'screenshot':(sum(screenshotBench)-max(screenshotBench)-min(screenshotBench))*1000/(times-2)if screenshot else None,
    }
@serialize(mutex)
def goto(quest):
    while not Detect(0,1).isMainInterface():pass
    fgoDevice.device.press(' ')
    fgoDevice.device.perform(*((' ',(600,))if Detect(.6).isTerminal()else('S',(1500,))))
    reishift(quest)
    schedule.sleep(.5)
    for _ in range(4):
        if Detect(.4).isQuestListBegin():break
        fgoDevice.device.swipe((1000,200),(1000,600))
    while not Detect(.4).isQuestFreeContains(quest[0]):fgoDevice.device.swipe((1000,600),(1000,200))
    while not Detect(.4).isQuestFreeFirst(quest[0]):fgoDevice.device.swipe((1000,395),(1000,300))
@serialize(mutex)
def weeklyMission():
    while not Detect(0,1).isMainInterface():pass
    fgoDevice.device.perform('B',(800,))
    while not Detect(.4).isWeeklyMission():pass
    fgoDevice.device.perform('2N',(100,1000))
    Detect().setupWeeklyMission()
    while not Detect.cache.isWeeklyMissionListEnd():
        fgoDevice.device.swipe((1000,600),(1000,300))
        Detect(.4).getWeeklyMission()
    x=[pulp.LpVariable('_'.join(str(j)for j in i),lowBound=0,cat=pulp.LpInteger)for i in missionQuest]
    prob=pulp.LpProblem('WeeklyMission',sense=pulp.LpMinimize)
    prob+=pulp.lpDot(missionMat[0],x)
    for count in(count for target,minion,count in Detect.cache.saveWeeklyMission()if(logger.info(f'Add [{"|".join(target)}],{minion},{count}')or True if(coefficient:=sum((j for i in target for j,k in zip(missionMat,missionTag)if i in k and(minion or'从者'in k)),numpy.zeros(missionMat.shape[1]))).any()else logger.error(f'Invalid Target [{"|".join(target)}],{minion},{count}'))):prob+=pulp.lpDot(coefficient,x)>=count
    prob.solve(pulp.PULP_CBC_CMD(msg=False))
    logger.info(f'AP: {prob.objective.value():.0f}')
    fgoDevice.device.press('\x67')
    return[(tuple(int(i)for i in v.name.split('_')),int(v.varValue))for v in prob.variables()if v.varValue]
class ClassicTurn:
    skillInfo=[[[0,0,0,7],[0,0,0,7],[0,0,0,7]],[[0,0,0,7],[0,0,0,7],[0,0,0,7]],[[0,0,0,7],[0,0,0,7],[0,0,0,7]],[[0,0,0,7],[0,0,0,7],[0,0,0,7]],[[0,0,0,7],[0,0,0,7],[0,0,0,7]],[[0,0,0,7],[0,0,0,7],[0,0,0,7]]]
    houguInfo=[[1,7],[1,7],[1,7],[1,7],[1,7],[1,7]]
    masterSkill=[[0,0,0,7],[0,0,0,7],[0,0,0,0,7]]
    def __init__(self):
        ClassicTurn.friendInfo=[[[-1,-1,-1,-1],[-1,-1,-1,-1],[-1,-1,-1,-1]],[-1,-1]]
        self.stage=0
        self.stageTurn=0
        self.servant=[0,1,2]
        self.orderChange=[0,1,2,3,4,5]
        self.countDown=[[[0,0,0],[0,0,0],[0,0,0]],[0,0,0]]
    def __call__(self,turn):
        self.stage,self.stageTurn=[t:=Detect(.2).getStage(),1+self.stageTurn*(self.stage==t)]
        self.friend=[Detect.cache.isServantFriend(i)for i in range(3)]
        if turn==1:
            Detect.cache.setupServantDead(self.friend)
            self.stageTotal=Detect.cache.getStageTotal()
            self.servant=[6 if self.servant[i]>=6 or Detect.cache.getFieldServantClassRank(i)is None else self.servant[i]for i in range(3)]
        else:
            for i in(i for i in range(3)if self.servant[i]<6 and Detect.cache.isServantDead(i,self.friend[i])):
                self.servant[i]=max(self.servant)+1
                self.countDown[0][i]=[0,0,0]
        logger.info(f'Turn {turn} Stage {self.stage} StageTurn {self.stageTurn} {self.servant}')
        if self.stageTurn==1:Detect.cache.setupEnemyGird()
        self.dispatchSkill()
        fgoDevice.device.perform(' ',(2100,))
        fgoDevice.device.perform(self.selectCard(),(300,300,2300,1300,6000))
    def dispatchSkill(self):
        self.countDown=[[[max(0,j-1)for j in i]for i in self.countDown[0]],[max(0,i-1)for i in self.countDown[1]]]
        while(s:=[(self.getSkillInfo(i,j,3),0,(i,j))for i in range(3)if self.servant[i]<6 for j in range(3)if self.countDown[0][i][j]==0 and(t:=self.getSkillInfo(i,j,0))and min(t,self.stageTotal)<<8|self.getSkillInfo(i,j,1)<=self.stage<<8|self.stageTurn and Detect.cache.isSkillReady(i,j)]+[(self.masterSkill[i][-1],1,(i,))for i in range(3)if self.countDown[1][i]==0 and self.masterSkill[i][0]and min(self.masterSkill[i][0],self.stageTotal)<<8|self.masterSkill[i][1]<=self.stage<<8|self.stageTurn]):
            _,cast,arg=min(s,key=lambda x:x[0])
            [self.castServantSkill,self.castMasterSkill][cast](*arg)
            fgoDevice.device.perform('\x08',(700,))
            while not Detect().isTurnBegin():pass
            Detect(.5)
    @logit(logger,logging.INFO)
    def selectCard(self):return''.join((lambda hougu,sealed,color,resist,critical:(fgoDevice.device.perform('\x67\x68\x69\x64\x65\x66'[numpy.argmax([Detect.cache.getEnemyHp(i)for i in range(6)])],(500,))if any(hougu)or self.stageTurn==1 else 0,['678'[i]for i in sorted((i for i in range(3)if hougu[i]),key=lambda x:self.getHouguInfo(x,1))]+['12345'[i]for i in sorted(range(5),key=(lambda x:-color[x]*resist[x]*(not sealed[x])*(1+critical[x])))]if any(hougu)else(lambda group:['12345'[i]for i in(lambda choice:choice+tuple({0,1,2,3,4}-set(choice)))(logger.debug('cardRank'+','.join(('  'if i%5 else'\n')+f'({j}, {k:5.2f})'for i,(j,k)in enumerate(sorted([(card,(lambda colorChain,firstCardBonus:sum((firstCardBonus+[1.,1.2,1.4][i]*color[j])*(1+critical[j])*resist[j]*(not sealed[j])for i,j in enumerate(card))+(not any(sealed[i]for i in card))*(4.8*colorChain+(firstCardBonus+1.)*(3 if colorChain else 1.8)*(len({group[i]for i in card})==1)*resist[card[0]]))(len({color[i]for i in card})==1,.3*(color[card[0]]==1.1)))for card in permutations(range(5),3)],key=lambda x:-x[1]))))or max(permutations(range(5),3),key=lambda card:(lambda colorChain,firstCardBonus:sum((firstCardBonus+[1.,1.2,1.4][i]*color[j])*(1+critical[j])*resist[j]*(not sealed[j])for i,j in enumerate(card))+(not any(sealed[i]for i in card))*(4.8*colorChain+(firstCardBonus+1.)*(3 if colorChain else 1.8)*(len({group[i]for i in card})==1)*resist[card[0]]))(len({color[i]for i in card})==1,.3*(color[card[0]]==1.1))))])(Detect.cache.getCardGroup()))[1])([self.servant[i]<6 and j and(t:=self.getHouguInfo(i,0))and self.stage>=min(t,self.stageTotal)for i,j in enumerate(Detect().isHouguReady())],Detect.cache.isCardSealed(),[[.8,1.,1.1][i]for i in Detect.cache.getCardColor()],[[1.,1.7,.6][i]for i in Detect.cache.getCardResist()],[i/10 for i in Detect.cache.getCardCriticalRate()]))
    def getSkillInfo(self,pos,skill,arg):return self.friendInfo[0][skill][arg]if self.friend[pos]and self.friendInfo[0][skill][arg]>=0 else self.skillInfo[self.orderChange[self.servant[pos]]][skill][arg]
    def getHouguInfo(self,pos,arg):return self.friendInfo[1][arg]if self.friend[pos]and self.friendInfo[1][arg]>=0 else self.houguInfo[self.orderChange[self.servant[pos]]][arg]
    def castServantSkill(self,pos,skill):
        fgoDevice.device.press(('ASD','FGH','JKL')[pos][skill])
        if Detect(.7).isSkillNone():
            logger.warning(f'Skill {pos} {skill} Disabled')
            self.countDown[0][pos][skill]=999
        elif Detect(.7).isSkillCastFailed():
            self.countDown[pos][skill]=1
            fgoDevice.device.press('J')
        elif t:=Detect.cache.getSkillTargetCount():fgoDevice.device.perform(['3333','2244','3234'][t-1][self.getSkillInfo(pos,skill,2)],(300,))
    def castMasterSkill(self,skill):
        self.countDown[1][skill]=15
        fgoDevice.device.perform('Q'+'WER'[skill],(300,300))
        if self.masterSkill[skill][2]:
            if skill==2 and self.masterSkill[2][3]:
                if self.masterSkill[2][2]-1 not in self.servant or self.masterSkill[2][3]-1 in self.servant:return fgoDevice.device.perform('\xBB',(300,))
                p=self.servant.index(self.masterSkill[2][2]-1)
                fgoDevice.device.perform(('TYUIOP'[p],'TYUIOP'[self.masterSkill[2][3]-max(self.servant)+1],'Z'),(300,300,2600))
                self.orderChange[self.masterSkill[2][2]-1],self.orderChange[self.masterSkill[2][3]-1]=self.orderChange[self.masterSkill[2][3]-1],self.orderChange[self.masterSkill[2][2]-1]
                fgoDevice.device.perform('\x08',(2300,))
                while not Detect().isTurnBegin():pass
                self.friend=[Detect(.5).isServantFriend(0),Detect.cache.isServantFriend(1),Detect.cache.isServantFriend(2)]
                Detect.cache.setupServantDead(self.friend)
            elif t:=Detect(.5).getSkillTargetCount():fgoDevice.device.perform(['3333','2244','3234'][t-1][self.masterSkill[skill][2]],(300,))
class Turn:
    normalAttackOnly=False
    def __init__(self):
        self.stage=0
        self.stageTurn=0
        self.countDown=[[[0,0,0],[0,0,0],[0,0,0]],[0,0,0]]
        self.useMasterSkills=True
        self.masterCodeChecked=False
        self.masterCode=None
    def __call__(self,turn):
        self.stage,self.stageTurn=[t:=Detect(.2).getStage(),1+self.stageTurn*(self.stage==t)]
        if turn==1:
            Detect.cache.setupServantDead()
            self.stageTotal=Detect.cache.getStageTotal()
            self.servant=[(lambda x:(x,)+servantData.get(x,(0,0,0,0,(0,0),((0,0),(0,0),(0,0)))))(Detect.cache.getFieldServant(i))for i in range(3)]
        else:
            for i in(i for i in range(3)if Detect.cache.isServantDead(i)or not self.servant[i][0]):
                self.servant[i]=(lambda x:(x,)+servantData.get(x,(0,0,0,0,(0,0),((0,0),(0,0),(0,0)))))(Detect.cache.getFieldServant(i))
                self.countDown[0][i]=[0,0,0]
        self._retryUnknownServants()
        logger.info(f'Turn {turn} Stage {self.stage} StageTurn {self.stageTurn} {[i[0]for i in self.servant]}')
        if self.stageTurn==1:Detect.cache.setupEnemyGird()
        self.enemy=[Detect.cache.getEnemyHp(i)for i in range(6)]
        self.dispatchSkill()
        if self.useMasterSkills and not self.normalAttackOnly:self.dispatchMasterSkills()
        fgoDevice.device.perform(' ',(2100,))
        fgoDevice.device.perform(self.selectCard(),(300,300,2300,1300,6000))
    def _retryUnknownServants(self):
        for attempt in range(3):
            known=any(i[0]for i in self.servant)
            pending=[i for i in range(3)if not self.servant[i][0]and(not known or Detect.cache.getFieldServantHp(i)>0)]
            if not pending:break
            if attempt==2:
                logger.warning(f'Servant recognition still unresolved in slots {pending} after 3 attempts')
                break
            logger.warning(f'Retrying servant recognition in slots {pending}, retry {attempt+1}/2')
            Detect(.5)
            for i in pending:
                self.servant[i]=(lambda x:(x,)+servantData.get(x,(0,0,0,0,(0,0),((0,0),(0,0),(0,0)))))(Detect.cache.getFieldServant(i))
            Detect.cache.setupServantDead()
        if not any(i[0]for i in self.servant):
            logger.error('No servant identified after 3 recognition attempts; refusing to select cards')
            raise RuntimeError('No servant identified after 3 recognition attempts')
    def dispatchSkill(self):
        self.countDown=[[[max(0,j-1)for j in i]for i in self.countDown[0]],[max(0,i-1)for i in self.countDown[1]]]
        if self.normalAttackOnly:return
        while skill:=[(0,i,j)for i in range(3)for j in range(3)if not self.countDown[0][i][j]and self.servant[i][0]and self.servant[i][6][j][0]and Detect.cache.isSkillReady(i,j)]: # +[(1,i)for i in range(3)if self.countDown[1][i]==0]:
            for i in skill:
                if i[0]==0:
                    match self.servant[i[1]][6][i[2]]:
                        case 1,_:
                            self.castServantSkill(i[1],i[2],i[1]+1)
                            continue
                        case 2,p:
                            np=[Detect.cache.getFieldServantNp(i)if self.servant[i][0]else 100 for i in range(3)]
                            match p:
                                case 0:
                                    if any(i<100 for i in np):
                                        self.castServantSkill(i[1],i[2],0)
                                        continue
                                case 1:
                                    target=numpy.argmin(np)
                                    if np[target]<100:
                                        self.castServantSkill(i[1],i[2],target+1)
                                        continue
                                case 2:
                                    np[i[1]]=100
                                    if any(i<100 for i in np):
                                        self.castServantSkill(i[1],i[2],0)
                                        continue
                                case 3|4:
                                    if self.stageTurn>1:
                                        self.castServantSkill(i[1],i[2],0)
                                        continue
                                case 5:
                                    if np[i[1]]<100:
                                        self.castServantSkill(i[1],i[2],i[1]+1)
                                        continue
                                case _:
                                    self.castServantSkill(i[1],i[2],0)
                                    continue
                        case 3,p:
                            np=[Detect.cache.getFieldServantNp(i)if self.servant[i][0]else 0 for i in range(3)]
                            match p:
                                case 0|3|4:
                                    if any(i>=100 for i in np):
                                        self.castServantSkill(i[1],i[2],0)
                                        continue
                                case 1:
                                    target=numpy.argmax(np)
                                    if np[target]>=100:
                                        self.castServantSkill(i[1],i[2],target+1)
                                        continue
                                case 2:
                                    np[i[1]]=0
                                    if any(i>=100 for i in np):
                                        self.castServantSkill(i[1],i[2],0)
                                        continue
                                case 5:
                                    if np[i[1]]>=100:
                                        self.castServantSkill(i[1],i[2],i[1]+1)
                                        continue
                                case _:
                                    self.castServantSkill(i[1],i[2],0)
                                    continue
                        case 4|5|6,_:
                            self.castServantSkill(i[1],i[2],0)
                            continue
                        case 7,p:
                            hp=[Detect.cache.getFieldServantHp(i)if self.servant[i][0]else 999999 for i in range(3)]
                            match p:
                                case 0:
                                    if any(i<6600 for i in hp):
                                        self.castServantSkill(i[1],i[2],0)
                                        continue
                                case 1:
                                    target=numpy.argmin(hp)
                                    if hp[target]<6600:
                                        self.castServantSkill(i[1],i[2],target+1)
                                        continue
                                case 2:
                                    hp[i[1]]=999999
                                    if any(i<6600 for i in hp):
                                        self.castServantSkill(i[1],i[2],0)
                                        continue
                                case 3|4:
                                    self.castServantSkill(i[1],i[2],0)
                                    continue
                                case 5:
                                    if hp[i[1]]<6600:
                                        self.castServantSkill(i[1],i[2],i[1]+1)
                                        continue
                                case _:
                                    self.castServantSkill(i[1],i[2],0)
                                    continue
                        case 8,_:
                            if any((lambda x:x[1]and x[0]==x[1])(Detect.cache.getEnemyNp(i))for i in range(6)):
                                self.castServantSkill(i[1],i[2],i[1]+1)
                                continue
                        case 9,_:
                            if any((lambda x:x[1]and x[0]==x[1])(Detect.cache.getEnemyNp(i))for i in range(6))or Detect.cache.getFieldServantHp(i[1])<3300:
                                self.castServantSkill(i[1],i[2],i[1]+1)
                                continue
                    self.countDown[0][i[1]][i[2]]=1
                else:...
    @logit(logger,logging.INFO)
    def selectCard(self):
        hint=[i[0]for i in self.servant if i[0]]
        if not hint:
            logger.error('No identified servant candidates for command-card matching')
            raise RuntimeError('No identified servant candidates for command-card matching')
        color,sealed,hougu,np,resist,critical,group=Detect().getCardColor()+[i[5][1]for i in self.servant],Detect.cache.isCardSealed(),Detect.cache.isHouguReady(),[Detect.cache.getFieldServantNp(i)<100 for i in range(3)],[[1,1.7,.6][i]for i in Detect.cache.getCardResist()],[i/10 for i in Detect.cache.getCardCriticalRate()],[next(j for j,k in enumerate(self.servant)if k[0]==i)for i in Detect.cache.getCardServant(hint)]+[0,1,2]
        if self.normalAttackOnly:hougu=[False,False,False]
        houguTargeted,houguArea,houguSupport=fgoMasterSkill.planned_hougu(self.servant,hougu,self.enemy,self.stage==self.stageTotal)
        hougu=[i+5 for i in houguSupport+houguArea+houguTargeted]
        if self.stageTurn==1 or houguTargeted or self.enemy[self.target]==0:
            self.target=numpy.argmax(self.enemy)
            fgoDevice.device.perform('\x67\x68\x69\x64\x65\x66'[self.target],(500,))
        self.enemy=[max(0,i-18000*len(houguArea))for i in self.enemy]
        if any(self.enemy)and self.enemy[self.target]==0:self.target=next(i for i in range(5,-1,-1)if self.enemy[i])
        for _ in houguTargeted:
            self.enemy[self.target]=max(0,self.enemy[self.target]-48000)
            if any(self.enemy)and self.enemy[self.target]==0:self.target=next(i for i in range(5,-1,-1)if self.enemy[i])
        def evaluate(card):return(lambda chainError:(lambda colorChain:(lambda firstBonus:
                sum(
                    ((.3*bool(firstBonus&4)+.1*bool(firstBonus&1)+[1.,1.2,1.4][i]*[1,.8,1.1][color[j]])*(1+min(1,critical[j]+.2*bool(firstBonus&2)))+bool(colorChain==2))*resist[j]*(not sealed[j])
                    for i,j in enumerate(card)if j<5
                )
                +4*(len([i for i in self.enemy if i])>1)*(self.enemy[self.target]<20000)*sum(bool(i)for i in numpy.diff([group[i]for i in card if i<5]))
                +(1.8 if colorChain==-1 else 3)*(not chainError and len({group[i]for i in card})==1)*resist[card[0]]
                +2.3*(colorChain==0)*len({group[i]for i in card if i<5 and np[group[i]]})
                +3*(colorChain==1)
            )(7 if colorChain==3 else 1<<color[card[0]]))(-1 if chainError else{(0,):0,(1,):1,(2,):2,(0,1,2):3}.get(tuple(set(color[i]for i in card)),-1)))(any(sealed[i]for i in card if i<5))
        card=list(max(permutations(range(5),3-len(hougu)),key=lambda x:evaluate(hougu+list(x))))
        return''.join(['12345678'[i]for i in hougu+card+list({0,1,2,3,4}-set(card))])
    def castServantSkill(self,pos,skill,target):
        fgoDevice.device.press(('ASD','FGH','JKL')[pos][skill])
        if Detect(.7).isSkillNone():
            logger.warning(f'Skill {pos} {skill} Disabled')
            self.countDown[0][pos][skill]=999
            fgoDevice.device.press('\x08')
        elif Detect.cache.isSkillCastFailed():
            logger.warning(f'Skill {pos} {skill} Cast Failed')
            self.countDown[0][pos][skill]=1
            fgoDevice.device.press('J')
        elif t:=Detect.cache.getSkillTargetCount():fgoDevice.device.perform(['3333','2244','3234'][t-1][f-5 if(f:=self.servant[pos][6][skill][1])in{6,7,8}else target]+'\x08',(300,700))
        else:fgoDevice.device.perform('\x08',(700,))
        while not Detect().isTurnBegin():pass
        Detect(.5)
    def _waitMasterTurn(self):
        stable=0
        for _ in range(40):
            detect=Detect(.25)
            stable=stable+1 if detect.isTurnBegin()and not detect.getMasterSkillDialog()else 0
            if stable==2:return detect
        raise TimeoutError('Master skill did not return to the battle command screen')
    def _openMasterPanel(self):
        detect=Detect(.2)
        if fgoMasterSkill.panel_open(detect.im):return detect
        fgoDevice.device.perform('Q',(500,))
        for _ in range(4):
            detect=Detect(.25)
            if fgoMasterSkill.panel_open(detect.im):return detect
        raise RuntimeError('Master skill panel did not open')
    def _closeMasterPanel(self):
        detect=Detect(.2)
        if detect.getMasterSkillDialog():
            fgoDevice.device.touch((425,425))
            detect=Detect(.4)
        if fgoMasterSkill.panel_open(detect.im):
            fgoDevice.device.perform('Q',(400,))
        detect=self._waitMasterTurn()
        if fgoMasterSkill.panel_open(detect.im):
            raise RuntimeError('Master skill panel did not close')
    def _recognizeMasterCode(self,detect):
        self.masterCodeChecked=True
        if XDetect.region!='CN':
            logger.warning('Automatic master skills currently support CN only; skipping this battle')
            return
        icons=fgoMasterSkill.recognize_icons(detect.im)
        self.masterCode=fgoMasterSkill.identify_code(icons)
        if self.masterCode is None:
            names=[]
            for slot in range(3):
                schedule.checkStop()
                fgoDevice.device.hold((907+88*slot,317))
                dialog=None
                for _ in range(4):
                    detect=Detect(.25)
                    if dialog:=detect.getMasterSkillDialog():break
                if dialog is None:
                    logger.warning('Could not read master skill description; skipping master skills this battle')
                    return
                names.append(dialog['name'])
                fgoDevice.device.touch((425,425))
                Detect(.4)
            self.masterCode=fgoMasterSkill.identify_code(icons,names)
        if self.masterCode is None:
            logger.warning('Unknown or ambiguous Mystic Code; skipping master skills this battle')
        else:
            logger.info(f'Mystic Code recognized: {self.masterCode["name"]}')
    def _masterNpPlan(self):
        fgoDevice.device.perform(' ',(900,))
        detect=Detect(.2)
        if detect.isTurnBegin():
            raise RuntimeError('Could not open command cards to plan master buffs')
        ready=detect.isHouguReady()
        targeted,area,_=fgoMasterSkill.planned_hougu(self.servant,ready,self.enemy,self.stage==self.stageTotal)
        fgoDevice.device.touch((1200,684),500)
        self._waitMasterTurn()
        return area+targeted
    def dispatchMasterSkills(self):
        if not self.useMasterSkills or self.normalAttackOnly:return
        if self.masterCodeChecked and self.masterCode is None:return
        if not self.masterCodeChecked and XDetect.region!='CN':
            self.masterCodeChecked=True
            logger.warning('Automatic master skills currently support CN only; skipping this battle')
            return
        detect=self._openMasterPanel()
        try:
            if not self.masterCodeChecked:self._recognizeMasterCode(detect)
            ready=[fgoMasterSkill.icon_score(detect.im,slot,skill['icon'])<fgoMasterSkill.READY_THRESHOLD
                   for slot,skill in enumerate(self.masterCode['skills'])]if self.masterCode else[]
        finally:
            self._closeMasterPanel()
        if self.masterCode is None:return
        slots=sorted(range(3),key=lambda slot:self.masterCode['skills'][slot]['id']not in fgoMasterSkill.CHARGE)
        planned=None
        for slot in slots:
            skill=self.masterCode['skills'][slot]
            skill_id=skill['id']
            if skill_id not in fgoMasterSkill.SUPPORTED or not ready[slot]:
                continue
            detect=Detect(.2)
            hp=[detect.getFieldServantHp(i)if self.servant[i][0]else 0 for i in range(3)]
            self._masterLiving=[i for i in range(3)if hp[i]>0]
            np=[detect.getFieldServantNp(i)if hp[i]>0 else 0 for i in range(3)]
            charged=any(current and current==maximum for current,maximum in(detect.getEnemyNp(i)for i in range(6)))
            if skill_id in fgoMasterSkill.BUFF and planned is None:
                planned=self._masterNpPlan()if any(value>=100 for value in np)else[]
            target=fgoMasterSkill.choose_target(skill_id,hp,np,planned or[],[s[5][1]for s in self.servant],charged)
            if target is not None and self.castMasterSkill(slot,target):
                if skill_id in fgoMasterSkill.CHARGE:planned=None
    def castMasterSkill(self,skill,target):
        expected=self.masterCode['skills'][skill]
        detect=self._openMasterPanel()
        if fgoMasterSkill.icon_score(detect.im,skill,expected['icon'])>=fgoMasterSkill.READY_THRESHOLD:
            logger.warning(f'Master skill {expected["name"]} is no longer ready')
            self._closeMasterPanel()
            return False
        fgoDevice.device.perform('WER'[skill],(400,))
        detect=Detect(.2)
        if dialog:=detect.getMasterSkillDialog():
            if fgoMasterSkill.normalize_name(dialog['name'])!=fgoMasterSkill.normalize_name(expected['name']):
                self._closeMasterPanel()
                raise RuntimeError('Master skill confirmation does not match the recognized skill')
            logger.info(f'Using master skill {dialog["name"]}, displayed cooldown {dialog["cooldown"]}')
            fgoDevice.device.touch((850,425))
            detect=Detect(.4)
        if detect.isSkillNone()or detect.isSkillCastFailed():
            logger.warning(f'Master skill {expected["name"]} was rejected by the game')
            fgoDevice.device.press('\x08')
            self._closeMasterPanel()
            return False
        count=detect.getSkillTargetCount()
        if target:
            for _ in range(8):
                if count:break
                detect=Detect(.25)
                count=detect.getSkillTargetCount()
            living=self._masterLiving
            if count!=len(living)or target-1 not in living:
                fgoDevice.device.press('\x08')
                self._closeMasterPanel()
                raise RuntimeError('Master skill target layout does not match the living servants')
            fgoDevice.device.perform(('3','24','234')[count-1][living.index(target-1)],(700,))
        elif count:
            fgoDevice.device.press('\x08')
            self._closeMasterPanel()
            raise RuntimeError('Unexpected master skill target dialog')
        self._waitMasterTurn()
        detect=self._openMasterPanel()
        consumed=fgoMasterSkill.icon_score(detect.im,skill,expected['icon'])>=fgoMasterSkill.READY_THRESHOLD
        self._closeMasterPanel()
        if not consumed:
            raise RuntimeError(f'Master skill {expected["name"]} did not enter cooldown; refusing to retry')
        return True
class Battle:
    def __init__(self,turnClass=Turn,idleActionDelay=0.5,allowStoryCompletion=False,useMasterSkills=True):
        self.turn=0
        self.turnProc=turnClass()
        self.turnProc.useMasterSkills=useMasterSkills
        self.rainbowBox=False
        self.idleActionDelay=max(0,idleActionDelay)
        self.allowStoryCompletion=allowStoryCompletion
    def __call__(self)->bool|None:
        self.start=time.time()
        self.material={}
        while True:
            if Detect(0,.3).isTurnBegin():
                self.turn+=1
                self.turnProc(self.turn)
            elif Detect.cache.isSpecialDropSuspended():
                schedule.checkKizunaReisou()
                logger.warning('Kizuna Reisou')
                Detect.cache.save('fgoLog/SpecialDrop')
                fgoDevice.device.press('\x1B')
            elif not self.rainbowBox and Detect.cache.isSpecialDropRainbowBox():self.rainbowBox=True
            elif Detect.cache.isBattleFinished():
                logger.info('Battle Finished')
                self.material=Detect(.4).getMaterial()
                if self.rainbowBox:
                    logger.warning('Special Drop')
                    schedule.checkSpecialDrop()
                    Detect.cache.save('fgoLog/SpecialDrop')
                return True
            elif Detect.cache.isBattleDefeated():
                logger.warning('Battle Defeated')
                schedule.checkDefeated()
                return False
            elif self.allowStoryCompletion and self.turn and(
                Detect.cache.isMainInterface()or Detect.cache.isInterludeList()
                or Detect.cache.isStorySkip()or Detect.cache.locateStorySkipConfirmButton()
            ):
                logger.info('Battle returned directly to story or navigation without a victory or defeat result')
                return None
            fgoDevice.device.perform('\xBB\x08',(100,100))
            if self.idleActionDelay:schedule.sleep(self.idleActionDelay)
    @property
    def result(self):
        return{
            'type':'Battle',
            'turn':self.turn,
            'time':time.time()-self.start,
            'material':self.material,
        }

def _advanceBattleResult(max_steps=10):
    for _ in range(max_steps):
        d=Detect(0,.3)
        if d.isLoading():
            schedule.sleep(.3)
            continue
        if _dismissInterludeNotification(d):
            continue
        if d.isBattleContinue()or d.isMainInterface()or d.isBattleFormation()or d.isChooseFriend()or d.isTurnBegin():
            return
        if _dismissFriendRequest(d):
            continue
        fgoDevice.device.press(' ')
        schedule.sleep(.4)

def skipStoryToBattle(timeout_s=180, auto_select_support=True, support_name='', skip_story=True, stop_on_ap_empty=False):
    """Advance story/dialog screens before auto battle.

    Returns "battle" when battle controls appear, "done" when the flow reaches a
    non-battle endpoint, and "timeout" when no stable endpoint is reached.
    """
    deadline=time.time()+timeout_s
    logged=False
    while time.time()<deadline:
        schedule.checkStop()
        d=Detect(0,.3)
        if stop_on_ap_empty and d.isApEmpty():
            raise RuntimeError('Interlude task stopped: not enough AP; no apples will be consumed')
        if _dismissInterludeNotification(d):
            continue
        if pos:=d.locateInterludeStart():
            logger.info('Confirming quest start before auto battle')
            fgoDevice.device.touch(pos,1200)
            continue
        if d.isTurnBegin():
            return 'battle'
        if d.isBattleFinished()or d.isBattleDefeated():
            return 'done'
        if d.isChooseFriend():
            if not auto_select_support:
                return 'done'
            _selectSupport(support_name)
            continue
        if d.isMainInterface()or d.isInterludeList()or d.isBattleContinue():
            return 'done'
        if d.isBattleFormationRestriction()or d.isAutoFormationPrompt()or d.isBattleFormation():
            _startFormation(d)
            continue
        if not skip_story:
            if d.isStorySkip() or d.locateStorySkipConfirmButton():
                return 'done'
            continue
        if not logged:
            logger.info('Skipping story/dialog before auto battle')
            logged=True
        _advanceStory(d)
    return 'timeout'

def skipStoryAfterBattle(timeout_s=90, skip_story=True):
    """Advance result screens and skip any post-battle story that appears."""
    deadline=time.time()+timeout_s
    logged=False
    while time.time()<deadline:
        schedule.checkStop()
        d=Detect(0,.3)
        if d.isLoading():
            schedule.sleep(.3)
            continue
        if _dismissInterludeNotification(d):
            continue
        if d.isMainInterface()or d.isInterludeList()or d.isBattleContinue()or d.isBattleFormation()or d.isChooseFriend()or d.isTurnBegin():
            return True
        if _dismissFriendRequest(d):
            continue
        if not skip_story:
            if d.isStorySkip()or d.locateStorySkipConfirmButton():
                return True
            fgoDevice.device.perform(' ',(700,))
            continue
        if not logged:
            logger.info('Skipping story/dialog after auto battle')
            logged=True
        _advanceStory(d)
    return False

def _dismissInterludeNotification(d):
    if pos:=d.locateServantUpdateCloseButton():
        logger.info('Closing servant profile update notification without opening the profile')
        fgoDevice.device.touch(pos,700)
        return True
    if pos:=d.locateInterludeUnlockCloseButton():
        logger.info('Closing newly unlocked interlude notification without redirecting navigation')
        fgoDevice.device.touch(pos,700)
        return True
    return False

def _dismissFriendRequest(d):
    if pos:=d.locateFriendRequestEndButton():
        logger.info('Ending support friend request without sending an application')
        fgoDevice.device.touch(pos,700)
        return True
    if d.isAddFriend():
        fgoDevice.device.perform('X',(300,))
        return True
    return False

def _advanceStory(d):
    if _dismissFriendRequest(d):
        return
    if d.isBattleFormationRestriction():
        _startFormation(d)
        return
    if _dismissPreBattlePopup(d):
        return
    if d.isAutoFormationPrompt():
        _useAutoFormation(d)
        return
    if skip:=d.locateStorySkipConfirmButton():
        fgoDevice.device.touch(skip,700)
        return
    if d.isStorySkip():
        _skipStory()
    elif d.isSpecialDropSuspended():
        fgoDevice.device.perform('\x1B',(300,))
    else:
        fgoDevice.device.perform(' ',(700,))

def _skipStory():
    fgoDevice.device.perform('\x08',(900,))
    fgoDevice.device.touch((827,562),700)

def _startFormation(d):
    if d.isBattleFormationRestriction():
        _resolveFormationRestriction()
        _confirmBattleStart()
    elif _dismissPreBattlePopup(d):
        return
    elif d.isAutoFormationPrompt():
        _useAutoFormation(d)
        _confirmBattleStart()
    else:
        _confirmBattleStart()

def _selectSupport(support_name=''):
    if pos:=Detect(0,.3).locateForcedSupport():
        logger.info('Selecting mandatory NPC support instead of searching by name')
        fgoDevice.device.touch(pos,700)
        return
    support_name=support_name.strip()
    if support_name:
        if _selectSupportByName(support_name):
            return
        logger.warning('Support OCR text not found after refresh; selecting top support: %s', support_name)
    _selectTopSupport()

def _dismissPreBattlePopup(d):
    for locator in ('locatePopupCloseButton','locatePopupCancelButton'):
        locate=getattr(d,locator,None)
        if not locate:
            continue
        try:pos=locate()
        except AttributeError:continue
        if pos:
            logger.info(f'Dismissing pre-battle popup at {pos}')
            fgoDevice.device.touch(pos,700)
            return True
    return False

def _selectTopSupport():
    logger.info('Selecting top support before auto battle')
    fgoDevice.device.press('8')

def _normalizeSupportText(text):
    return re.sub(r'\s+','',text).casefold()

def _supportTextOnScreen(d, support_name):
    needle=_normalizeSupportText(support_name)
    rows=(
        ((150,150,1140,275),(845,203)),
        ((150,325,1140,450),(845,383)),
        ((150,500,1140,625),(845,563)),
    )
    for rect,pos in rows:
        try:
            crop=d._crop(rect)
            text=d.ocr.ocrText(crop)+'|'.join(d.ocr.ocrArea(crop))
        except(TypeError,ValueError,IndexError):
            continue
        if needle in _normalizeSupportText(text):
            logger.info('Matched support OCR text: %s', text)
            return pos
    return None

def _refreshSupportList():
    logger.info('Refreshing support list before retrying OCR support search')
    fgoDevice.device.perform('\xBAK',(500,1000))
    while not Detect(.2).isChooseFriend():
        if Detect.cache.isNoFriend():
            schedule.sleep(10)
            fgoDevice.device.perform('\xBAK',(500,1000))

def _scanSupportByName(support_name, maxScrolls=20):
    for _ in range(maxScrolls):
        d=Detect(0,.3)
        if _dismissPreBattlePopup(d):
            continue
        if pos:=_supportTextOnScreen(d,support_name):
            fgoDevice.device.touch(pos,700)
            return True
        if d.isFriendListEnd():
            return False
        fgoDevice.device.swipe((400,600),(400,200))
        Detect(.4)
    return False

def _selectSupportByName(support_name):
    logger.info('Searching support by OCR text: %s', support_name)
    if _scanSupportByName(support_name):
        return True
    _refreshSupportList()
    if _scanSupportByName(support_name):
        return True
    logger.warning('Support OCR text not found after refresh: %s', support_name)
    return False

def _clearFormationRestrictions(d,maxDialogs=10):
    for _ in range(maxDialogs):
        schedule.checkStop()
        if not d.isBattleFormationRestriction():
            return d
        if not(pos:=d.locateFormationRestrictionCloseButton()):
            raise ScriptStop('Formation restriction close button not found')
        logger.info('Closing formation condition dialog before continuing formation')
        fgoDevice.device.touch(pos,700)
        d=Detect(.3,.3)
    if d.isBattleFormationRestriction():
        raise ScriptStop(f'Formation condition dialogs did not clear after {maxDialogs} dismissals')
    return d

def _useAutoFormation(d=None):
    logger.info('Using auto formation before auto battle')
    if d is None:d=Detect(0,.3)
    d=_clearFormationRestrictions(d)
    if not d.isAutoFormationPrompt()and not d.locateAutoFormationConfirmButton():
        fgoDevice.device.perform('\xDE',(1000,))
        d=_clearFormationRestrictions(Detect(.5,.3))
    for attempt in range(10):
        schedule.checkStop()
        if pos:=d.locateAutoFormationConfirmButton():
            break
        if attempt<9:
            d=_clearFormationRestrictions(Detect(.5,.3))
    else:
        raise ScriptStop('Auto formation confirmation button not found')
    fgoDevice.device.touch(pos)
    schedule.sleep(1.5)
    for attempt in range(10):
        d=_clearFormationRestrictions(Detect(.5,.3))
        if not d.isAutoFormationPrompt()and not d.locateAutoFormationConfirmButton()and(pos:=d.locateFormationDecideButton()):
            break
    else:
        raise ScriptStop('Formation decide button not found after auto formation')
    fgoDevice.device.touch(pos,1000)

def _confirmBattleStart():
    fgoDevice.device.perform(' M ',(2000,2000,10000))

def findNextChapter(timeout_s=30,steps=2,target_offset_y=130,settle_ms=1200,on_progress=None):
    """Follow the highlighted 下一个 marker to the pre-battle screen."""
    _notify=on_progress if callable(on_progress)else lambda _:None
    marker_targets=(
        ('sidebar',(560,80,1280,180),(230,55)),
        ('map',(0,80,1000,650),(0,target_offset_y)),
    )
    clicked=[]
    deadline=time.time()+timeout_s
    while time.time()<deadline:
        schedule.checkStop()
        d=Detect(0,.3)
        if d.isBattleFormation()or d.isChooseFriend()or d.isTurnBegin():
            return {'clicks':clicked,'reached_pre_battle':True,'reached_battle':True}
        if d.isStorySkip():
            return {'clicks':clicked,'reached_pre_battle':True,'reached_battle':False}
        if start:=d.locateBattleWarningStartButton():
            logger.info(f'Confirming battle warning at {start}')
            _notify('Confirming battle warning')
            fgoDevice.device.touch(start,settle_ms)
            continue
        if len(clicked)>=steps:
            continue
        _notify(f'Finding next marker {len(clicked)+1}/{steps}')
        for kind,rect,offset in marker_targets:
            pos=d.findNextMarker(rect)
            if not pos:
                continue
            target=(max(0,min(1279,int(pos[0]+offset[0]))),max(0,min(719,int(pos[1]+offset[1]))))
            logger.info(f'Clicking {kind} next marker {len(clicked)+1}/{steps}: marker={pos}, target={target}')
            fgoDevice.device.touch(target,settle_ms)
            clicked.append({'kind':kind,'marker':pos,'target':target})
            break
    if clicked:
        return {'clicks':clicked,'reached_pre_battle':False,'reached_battle':False}
    raise TimeoutError(f'Next marker not found within {timeout_s}s')

def _matchInterludeEntry(entries,name):
    exact=next((item for item in entries if item['name']==name),None)
    if exact is not None:return exact
    def titleKey(title):
        return title[:-1]if title.endswith(('.', '．'))and not title[:-1].endswith(('.', '．'))else title
    key=titleKey(name)
    matches=[item for item in entries if titleKey(item['name'])==key]
    if len(matches)>1:
        raise RuntimeError(f"Ambiguous interlude title after ignoring a trailing dot: {name}; recognized rows: {[item['name']for item in matches]}")
    if not matches:return None
    logger.warning('Matching interlude title with a single trailing OCR dot ignored: %r -> %r',matches[0]['name'],name)
    return {**matches[0],'name':name}

def findNextInterlude(timeout_s=60,on_progress=None):
    return _findNextServantQuest('interlude',timeout_s,on_progress)

def findNextRankUpQuest(timeout_s=60,on_progress=None):
    return _findNextServantQuest('rank_up',timeout_s,on_progress)

def _findNextServantQuest(kind,timeout_s=60,on_progress=None):
    """Navigate Chaldea Gate servant quests to the existing auto-battle entry point."""
    if kind not in{'interlude','rank_up'}:
        raise ValueError(f'Unsupported servant quest kind: {kind}')
    rank_up=kind=='rank_up'
    title='Rank-up'if rank_up else'Interlude'
    noun='rank-up quest'if rank_up else'interlude'
    if XDetect.region!='CN':
        raise ValueError(f'Automatic {noun} navigation currently supports the CN client only')
    if timeout_s<=0:
        raise ValueError(f'{title} navigation timeout must be positive')
    notify=on_progress if callable(on_progress)else lambda _:None
    deadline=time.monotonic()+timeout_s
    selected=None
    selection_attempts=0
    retry_at=0
    stage_read_attempts=0
    stage_retry_at=0
    rewind=True
    terminal=False
    scrolls=0
    waiting_return=False
    entrance=None
    while time.monotonic()<deadline:
        schedule.checkStop()
        d=Detect(0,.3)
        get_entries=d.getRankUpEntries if rank_up else d.getInterludeEntries
        if _dismissInterludeNotification(d):
            continue
        if d.isApEmpty():
            raise RuntimeError(f'{title} task stopped: not enough AP; no apples will be consumed')
        if d.isBattleDefeated():
            raise RuntimeError(f'{title} task stopped after a defeat')
        if d.isTurnBegin()or d.isChooseFriend()or d.isBattleFormation()or d.isBattleFormationRestriction()or d.isAutoFormationPrompt()or d.isStorySkip():
            return {'ready':True,'entry':selected}
        if pos:=d.locateInterludeStart():
            fgoDevice.device.touch(pos,1200)
            deadline=time.monotonic()+timeout_s
            continue
        returning=None if rank_up else d.locateInterludeReturn()
        if returning:
            if waiting_return or(selected and not selected['stage']):
                continue
            if selected:
                if time.monotonic()<stage_retry_at:
                    continue
                entries=get_entries()
                if not entries:
                    continue
                entry=_matchInterludeEntry(entries,selected['name'])
                if entry is None:
                    stage_read_attempts+=1
                    names=[item['name']for item in entries]
                    logger.warning('Interlude %s not yet found on its story stage (%d/3); recognized rows: %s',selected['name'],stage_read_attempts,names)
                    if stage_read_attempts>=3:
                        raise RuntimeError(f"Interlude not found on its story stage after 3 reads: {selected['name']}; recognized rows: {names}")
                    notify(f"Waiting for story-stage interlude {stage_read_attempts}/3: {selected['name']}")
                    stage_retry_at=time.monotonic()+1
                    continue
                selected=entry
                notify(f"Opening interlude: {entry['name']}")
                fgoDevice.device.touch(entry['target'],1200)
            else:
                notify('Returning to the interlude list')
                fgoDevice.device.touch(returning,1200)
                rewind=True
                waiting_return=True
            deadline=time.monotonic()+timeout_s
            continue
        waiting_return=False
        if (d.isRankUpList()if rank_up else d.isInterludeList()):
            if selected:
                if time.monotonic()<retry_at or not d.isMainInterface():
                    continue
                current=_matchInterludeEntry(get_entries(),selected['name'])
                if current is None:
                    raise RuntimeError(f"Selected {noun} is no longer visible: {selected['name']}")
                if current['stage']!=selected['stage']:
                    raise RuntimeError(f"Selected {noun} changed before it opened: {selected['name']}")
                if selection_attempts>=3:
                    raise TimeoutError(f"{title} did not open after 3 attempts: {selected['name']}")
                selection_attempts+=1
                selected=current
                logger.warning('%s selection stayed on the list; retrying %s (%d/3)',title,selected['name'],selection_attempts)
                notify(f"Retrying {noun} selection {selection_attempts}/3: {selected['name']}")
                fgoDevice.device.touch(selected['target'],1200)
                retry_at=time.monotonic()+2
                continue
            if rewind and not d.isQuestListBegin():
                notify(f'Rewinding {noun} list')
                fgoDevice.device.swipe((1000,180),(1000,560))
            else:
                rewind=False
                entries=get_entries()
                if entries:
                    selected=entries[0]
                    notify(f"Opening {noun}: {selected['name']}")
                    fgoDevice.device.touch(selected['target'],1200)
                    selection_attempts=1
                    retry_at=time.monotonic()+2
                elif d.isInterludeListEnd():
                    notify(f'No unlocked unfinished {noun}s remain')
                    return {'ready':False,'entry':None}
                else:
                    notify(f'Scanning {noun} list')
                    fgoDevice.device.swipe((1000,560),(1000,180))
            scrolls+=1
            if scrolls>120:
                raise RuntimeError(f'{title} list could not be scanned within 120 scrolls')
            deadline=time.monotonic()+timeout_s
            continue
        if pos:=(d.locateRankUpEntrance()if rank_up else d.locateInterludeEntrance()):
            if pos==entrance:
                continue
            notify(f'Opening Chaldea Gate / {noun} list')
            fgoDevice.device.touch(pos,1200)
            entrance=pos
            deadline=time.monotonic()+timeout_s
            continue
        if d.isMainInterface()and not terminal:
            notify('Returning to Terminal')
            fgoDevice.device.press(' ')
            fgoDevice.device.perform(*((' ',(600,))if Detect(.6).isTerminal()else('S',(1500,))))
            terminal=True
            continue
        if terminal and d.isMainInterface()and not d.isQuestListBegin():
            fgoDevice.device.swipe((1000,180),(1000,560))
    raise TimeoutError(f'{title} navigation did not reach a known endpoint within {timeout_s}s')

def _fixFormationRestriction():
    logger.info('Formation restriction detected; clearing condition dialogs and using auto formation')
    d=_clearFormationRestrictions(Detect(0,.3))
    _useAutoFormation(d)

def _resolveFormationRestriction(maxAttempts=3):
    for _ in range(maxAttempts):
        _fixFormationRestriction()
        d=Detect(1,.3)
        if not d.isBattleFormationRestriction():
            return
    raise ScriptStop('Formation restriction could not be resolved with auto formation')

def _selectQuest(questIndex,quest=None):
    if questIndex in range(3):return fgoDevice.device.press('84L'[questIndex])
    if questIndex!=3:raise ValueError(f'Unsupported free-quest index: {questIndex}')
    if quest is None or len(quest)!=4 or quest[-1]!=questIndex:
        raise ValueError('Fourth free-quest selection requires its full matching quest tuple')
    from fgoQuestCatalog import _parse_i18n
    lang={'CN':'zh','JP':'ja'}.get(XDetect.region)
    if lang is None:raise ScriptStop(f'Fourth free-quest title is unavailable for region {XDetect.region}')
    title=_parse_i18n(lang).get('-'.join(map(str,quest)),'').partition(' / ')[2]
    if not title:raise ScriptStop(f'Localized free-quest title not found for {quest}')
    for attempt in range(7):
        d=Detect(.8)
        if not d.isMainInterface()or not d.isQuestFreeContains(quest[0]):
            raise ScriptStop(f'Free-quest list is not visible for {quest}')
        if pos:=d.locateQuestName(title):
            logger.info(f'Selecting free quest {quest}: {title}')
            return fgoDevice.device.touch(pos)
        if attempt<6:fgoDevice.device.swipe((1000,550),(1000,300),800)
    raise ScriptStop(f'Free quest {quest} ({title}) not found after scrolling; check its unlock requirements')

class Main:
    teamIndex=0
    autoFormation=False
    def __init__(self,appleTotal=0,appleKind=0,battleClass=Battle):
        self.appleTotal=appleTotal
        self.appleKind=appleKind
        self.battleClass=battleClass
    @serialize(mutex)
    def __call__(self,questIndex=0,battleTotal=None,quest=None):
        self.prepare()
        while True:
            self.battleProc=self.battleClass()
            while True:
                if Detect(.3,.3).isMainInterface():
                    if self.battleCount==battleTotal:return logger.info('Operation Unit Completed')
                    _selectQuest(questIndex,quest)
                    if questIndex<3:questIndex=0
                    if Detect(1.2).isBattleContinue():fgoDevice.device.press('K')
                    elif Detect.cache.isSkillCastFailed():
                        fgoDevice.device.press('J')
                        return logger.info('No Storm Pot')
                    if Detect(.7,.3).isApEmpty()and not self.eatApple():return logger.info('Ap Empty')
                    self.chooseFriend()
                    while True:
                        d=Detect(0,.3)
                        if _dismissPreBattlePopup(d):continue
                        if d.isBattleFormation():break
                    if d.isBattleFormationRestriction():
                        _resolveFormationRestriction()
                    else:
                        if self.teamIndex and d.getTeamIndex()+1!=self.teamIndex:fgoDevice.device.perform('\x70\x71\x72\x73\x74\x75\x76\x77\x78\x79\x7A\x7B\x7C\x7D\x7E'[self.teamIndex-1],(1000,))
                        if self.autoFormation:_useAutoFormation(d)
                    _confirmBattleStart()
                    d=Detect(0,.3)
                    if _dismissPreBattlePopup(d):
                        _confirmBattleStart()
                        d=Detect(0,.3)
                    if d.isBattleFormationRestriction():
                        _resolveFormationRestriction()
                        _confirmBattleStart()
                    break
                elif Detect.cache.isBattleContinue():
                    if self.battleCount==battleTotal:
                        fgoDevice.device.press('F')
                        return logger.info('Operation Unit Completed')
                    fgoDevice.device.press('K')
                    if Detect(.7,.3).isApEmpty()and not self.eatApple():return logger.info('Ap Empty')
                    self.chooseFriend()
                    schedule.sleep(6)
                    break
                elif Detect.cache.isSkillCastFailed():
                    fgoDevice.device.press('J')
                    return logger.info('No Storm Pot')
                elif Detect.cache.isTurnBegin():break
                elif _dismissFriendRequest(Detect.cache):continue
                elif _dismissPreBattlePopup(Detect.cache):continue
                elif Detect.cache.isSpecialDropSuspended():fgoDevice.device.perform('\x1B',(300,))
                fgoDevice.device.press('\xBB')
            self.battleCount+=1
            if hasattr(self,'on_progress')and self.on_progress:self.on_progress(self)
            logger.info(f'Battle {self.battleCount}')
            if self.battleProc():
                battleResult=self.battleProc.result
                self.battleTurn+=battleResult['turn']
                self.battleTime+=battleResult['time']
                self.material={i:self.material.get(i,0)+battleResult['material'].get(i,0)for i in self.material|battleResult['material']}
                _advanceBattleResult()
            else:
                self.defeated+=1
                fgoDevice.device.perform('CIK',(500,500,500))
            schedule.checkStopLater()
    def prepare(self):
        self.start=time.time()
        self.material={}
        self.battleCount=0
        self.battleTurn=0
        self.battleTime=0
        self.defeated=0
    @property
    def result(self):return{
            'type':'Main',
            'time':time.time()-self.start,
            'battle':self.battleCount,
            'defeated':self.defeated,
            'turnPerBattle':self.battleTurn/(self.battleCount-self.defeated)if self.battleCount-self.defeated else 0,
            'timePerBattle':self.battleTime/(self.battleCount-self.defeated)if self.battleCount-self.defeated else 0,
            'material':self.material,
        }
    @logit(logger,logging.INFO)
    def eatApple(self):
        if not self.appleTotal:return fgoDevice.device.press('Z')
        if self.appleKind==3:fgoDevice.device.perform('V',(600,))
        fgoDevice.device.perform('W4K48'[self.appleKind]+'L',(600,1200))
        self.appleTotal-=1
        return self.appleTotal+1
    @logit(logger,logging.INFO)
    def chooseFriend(self):
        refresh=False
        while not Detect(0,.3).isChooseFriend():
            if _dismissPreBattlePopup(Detect.cache):
                continue
            if Detect.cache.isNoFriend():
                if refresh:schedule.sleep(10)
                fgoDevice.device.perform('\xBAK',(500,1000))
                refresh=True
                continue
            if Detect.cache.isBattleFormation():return
        if not friendImg.flush():return fgoDevice.device.press('8')
        while True:
            timer=time.time()
            while True:
                if _dismissPreBattlePopup(Detect.cache):
                    Detect(.3)
                    continue
                for i in(i for i,j in friendImg.items()if(lambda pos:pos and(fgoDevice.device.touch(pos),True)[-1])(Detect.cache.findFriend(j))):
                    ClassicTurn.friendInfo=(lambda r:(lambda p:[
                        [[-1 if p[i*4+j]=='X'else int(p[i*4+j],16)for j in range(4)]for i in range(3)],
                        [-1 if p[i+12]=='X'else int(p[i+12],16)for i in range(2)],
                    ])(r.group())if r else[[[-1,-1,-1,-1],[-1,-1,-1,-1],[-1,-1,-1,-1]],[-1,-1]])(re.match('([0-9X]{3}[0-9A-FX]){3}[0-9X][0-9A-FX]$',i.replace('-','')[-14:].upper()))
                    return i
                if Detect.cache.isFriendListEnd():break
                fgoDevice.device.swipe((400,600),(400,200))
                Detect(.4)
            if refresh:schedule.sleep(max(0,timer+10-time.time()))
            fgoDevice.device.perform('\xBAK',(500,1000))
            refresh=True
            while not Detect(.2).isChooseFriend():
                if Detect.cache.isNoFriend():
                    schedule.sleep(10)
                    fgoDevice.device.perform('\xBAK',(500,1000))
class Operation(list,Main):
    def __init__(self,data=(),*args,**kwargs):
        list.__init__(self,data)
        Main.__init__(self,*args,**kwargs)
    def __call__(self):
        super().prepare()
        if not self:super().__call__()
        while self:
            quest,times=self[0]
            del self[0]
            goto(quest)
            super().__call__(quest[-1],self.battleCount+times if times else None,quest=quest)
    def prepare(self):pass
