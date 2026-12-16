"""Cave rules: on an underground map, siege machines need a clear shot and sight shrinks where rock crowds
round a unit (owner 2026-12-11: tunnel walls must feel solid; 2026-12-15: "The underground field of view needs done
for 1.0", and the siege rule with it). Written into the map's own map.ini, so it changes nothing outside that map.

How: the game's own height-of-ground sight rule (VisionBonusPercentPerFoot and its fields, which Isengard's and
Mordor's hordes already use for high ground), given a floor below zero: a unit's sight is scaled by 1 + (its height
- the mean ground height 200 round it) x 1.0% a foot, held between -60% and 0%. In a tunnel between 70-100
high walls sight comes out at about half; in an open hall it stays as it is. Catapults and trebuchets get the
ATTACK_NEEDS_LINE_OF_SIGHT tag archers, giants and the Isengard ballista already carry ('+' adds it to whatever list
the installed release has).

The units: every player unit that clears the fog, present in the stock game and in every 1.09 release
(local/scratch/cave_rules/units.py, read-only from the sandbox's archives). A map.ini Object block naming a unit
the game lacks hangs it, so only names found in all of them are here. Tried in the sandbox kit
(local/scratch/cave_rules) before it ships.
"""
MIN_PCT, PER_FOOT, RADIUS, SEGMENTS = -60, 1.0, 200, 12
SIEGE = ('MordorCatapult', 'DwarvenCatapult', 'GondorTrebuchet')

# Units whose own ini already has a height sight rule (hordes): only the floor and the sampling are added.
HAS_RULE = (
    'DwarvenAxeThrowerHorde', 'DwarvenAxeThrowerHorde_Summoned', 'DwarvenBattleWagon', 'DwarvenCatapult',
    'DwarvenCatapultFortress', 'DwarvenDain', 'DwarvenGimli', 'DwarvenGloin', 'DwarvenGuardianHorde',
    'DwarvenGuardianHorde_Summoned', 'DwarvenMenOfDaleHorde', 'DwarvenMenOfDaleHordeInn',
    'DwarvenMenOfDaleHorde_Summoned', 'DwarvenMinasMorgulCatapult', 'DwarvenPhalanxHorde',
    'DwarvenPhalanxHordePorcupine', 'DwarvenPhalanxHordePorcupine_Summoned', 'DwarvenPhalanxHorde_Summoned',
    'DwarvenWallCatapult', 'ElvenArwen', 'ElvenCeleborn', 'ElvenElrond', 'ElvenGlorfindel', 'ElvenHaldir',
    'ElvenLegolas', 'ElvenLorienArcherHorde', 'ElvenLorienWarriorHorde', 'ElvenMirkwoodArcherHorde',
    'ElvenMithlondSentryHorde', 'ElvenMithlondSentryHordePorcupine', 'ElvenRivendellLancerHorde',
    'ElvenThranduil', 'ElvenVigilantEnt', 'EvilEreborDwarvenCat', 'EvilMenBlackRider',
    'EvilMenBlackRiderMounted', 'GoblinArcherHorde', 'GoblinArcherHordeInn',
    'GoblinArcherHorde_FromDefectedLair', 'GoblinFighterHorde', 'GoblinFighterHorde_FromDefectedLair',
    'GoblinSpiderRiderHorde', 'GoblinsWildmanHordeInn', 'GondorAragorn', 'GondorAragornMP', 'GondorArcherHorde',
    'GondorArcherHorde_Summoned', 'GondorBoromir', 'GondorFaramir', 'GondorFaramirCavalry',
    'GondorFighterHorde', 'GondorFighterHordeBlock', 'GondorFighterHorde_Summoned', 'GondorGandalf',
    'GondorGandalfCavalry', 'GondorGandalfGrey', 'GondorGandalfWhite', 'GondorKnightHorde',
    'GondorKnightHorde_Summoned', 'GondorMinasMorgulTrebuchet', 'GondorRangerHorde',
    'GondorRangerHorde_Summoned', 'GondorRangerInnHorde', 'GondorTowerShieldGuardHorde',
    'GondorTowerShieldGuardHordePorcupine', 'GondorTowerShieldGuardHorde_Summoned', 'GondorTrebuchet',
    'GondorTrebuchetWall', 'IsengardBallista', 'IsengardBeserker', 'IsengardCorsairsOfUmbarHordeInn',
    'IsengardFighterHorde', 'IsengardFighterHordeBlock', 'IsengardFortressBallista', 'IsengardLurtz',
    'IsengardPikemanHorde', 'IsengardPikemanHordePorcupine', 'IsengardSaruman', 'IsengardSharku',
    'IsengardUrukCrossbowHorde', 'IsengardWallBallista', 'IsengardWargRiderHorde', 'IsengardWildmanHorde',
    'IsengardWildmanHordeInn', 'IsengardWildmanHorde_Summoned', 'IsengardWormTongue', 'MenTrebuchetFortress',
    'MordorArcherHorde', 'MordorArcherHordeForBlackGate', 'MordorAttackTroll', 'MordorAttackTroll_Summoned',
    'MordorCatapult', 'MordorCorsairsOfUmbar', 'MordorCorsairsOfUmbarHorde', 'MordorCorsairsOfUmbarHordeInn',
    'MordorEasterlingHorde', 'MordorEasterlingHordePorcupine', 'MordorFighterHorde',
    'MordorFighterHorde_Summoned', 'MordorFortressCatapult', 'MordorGoblinArcherHorde',
    'MordorHaradrimArcherHorde', 'MordorHaradrimArcherHordeOnMumakil', 'MordorMinasMorgulCatapult',
    'MordorMumakil', 'MordorWallCatapult', 'RohanElvenWarriorHorde', 'RohanElvenWarriorHorde_Summoned',
    'RohanEntAsh', 'RohanEntBase', 'RohanEntBirch', 'RohanEntBirch_Summoned', 'RohanEntFir',
    'RohanEntFir_Summoned', 'RohanEomer', 'RohanEomerCavalry', 'RohanEowyn', 'RohanEowynDisguised',
    'RohanGimli', 'RohanLegolas', 'RohanRohirrimHorde', 'RohanRohirrimHorde_Summoned', 'RohanTheoden',
    'RohanTheodenCavalry', 'RohanTreeBerd', 'WildCorsairsOfUmbarHordeInn', 'WildGoblinKing',
    'WildMarauderHorde', 'WildMarauderHordePorcupine', 'WildMountainGiant', 'WildMountainGiantSentry',
    'WildMountainGiant_Summoned', 'WildShelob', 'WildSpiderlingHorde', 'WildSpiderling_Slaved',
    'WildSpiderling_Summoned',
)

# The rest: the whole rule, with no bonus above the ground round them (MaxVisionBonusPercent 0%).
PLAIN = (
    'CaveTroll_Huge', 'CaveTroll_Slaved', 'Drogoth', 'DwarvenBatteringRam', 'DwarvenDemolisher',
    'DwarvenPorter', 'EGH_SlowTransport', 'ElvenBattleShip', 'ElvenFireShip', 'ElvenFortressEagle',
    'ElvenGaladriel', 'ElvenGaladriel_RingHero', 'ElvenPorter', 'ElvenShip_Interface', 'ElvenShoreBombardShip',
    'ElvenTransportShip', 'EvilFireShip', 'EvilMenCorsairShip', 'EvilMenTestCorsairShip',
    'EvilMenTransportShip', 'EvilShip_Interface', 'EvilShoreBombardShip', 'FireDrake_Slaved', 'GoblinCaveTroll',
    'GoblinCaveTroll_FromTrollLair', 'GondorGwaihir', 'GondorGwaihir_Summoned', 'HobbitCivilian',
    'HobbitCivilianFemale', 'HobbitCivilianHorde', 'IsengardBatteringRam', 'IsengardPorter', 'IsengardRamCrew',
    'MenPorter', 'MordorBatteringRam', 'MordorCatapultDEMO', 'MordorCaveTroll_Summoned', 'MordorCorsairBanner',
    'MordorDrummerTroll', 'MordorFellBeast', 'MordorFellBeastInterface', 'MordorGothmog', 'MordorGrond',
    'MordorMountainTroll', 'MordorMouthOfSauron', 'MordorMouthOfSauronCalvalry', 'MordorPorter',
    'MordorRamCrew', 'MordorSauron', 'MordorSauron_RingHero', 'MordorWitchKing', 'MordorWitchKingOnFellBeast',
    'MordorWitchKing_Mounted', 'RohanArcherHorde', 'RohanArcherHordeSkirmishFormation',
    'RohanHobbitFriendsHorde', 'RohanHobbitFriendsHordeInn', 'RohanHobbitFriendsHorde_Summoned',
    'RohanHobbitHorde', 'RohanHobbitHordeFrodoSam', 'RohanHobbitHordeMerryPippin',
    'SpellBookDragonStrikeDragon', 'SummonedDragon', 'SummonedDragonJH1', 'TomBombadil',
    'TutorialElvenBattleShip', 'WargSentry', 'WatcherHead', 'WildBannerGoblin', 'WildBannerMarauder',
    'WildBannerSpiderRider', 'WildFireDrake', 'WildFireDrake_Summoned', 'WildFortressFireDrake', 'WildPorter',
    'Wyrm',
)


def text():
    """The map.ini text for an underground map."""
    out = ['; Cave rules (BFME2 Map Forge): siege machines need a clear shot; sight shrinks where rock crowds round a unit.']
    for name in sorted(HAS_RULE + PLAIN):
        lines = [f'Object {name}']
        if name in SIEGE:
            lines.append('  KindOf = +ATTACK_NEEDS_LINE_OF_SIGHT')
        if name in PLAIN:
            lines += [f'  VisionBonusPercentPerFoot = {PER_FOOT}%', f'  VisionBonusTestRadius = {RADIUS}',
                      '  MaxVisionBonusPercent = 0%']
        lines += [f'  VisionBonusTestSegments = {SEGMENTS}', f'  MinVisionBonusPercent = {MIN_PCT}%', 'End', '']
        out += lines
    return '\n'.join(out) + '\n'
