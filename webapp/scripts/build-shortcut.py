"""Build a deterministic binary workflow with Python 3.8+ and no dependencies."""
from pathlib import Path
import plistlib
import uuid

actions = []


def identifier():
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://mirrxor.com/watch/{len(actions)}")).upper()


def action(kind, name="", **parameters):
    uid = identifier()
    actions.append(dict(WFWorkflowActionIdentifier="is.workflow.actions." + kind,
                        WFWorkflowActionParameters=dict(UUID=uid, **parameters)))
    return dict(Type="ActionOutput", OutputUUID=uid, OutputName=name)


def state(kind, value):
    return dict(WFSerializationType=kind, Value=value)


def variable(ref):
    return state("WFTextTokenAttachment", ref)


def text(*refs):
    return state("WFTextTokenString", dict(
        string="|".join("\ufffc" for _ in refs),
        attachmentsByRange={f"{{{2*i}, 1}}": ref for i, ref in enumerate(refs)}))


def condition(ref):
    group = identifier()
    action("conditional", GroupingIdentifier=group, WFControlFlowMode=0,
           WFCondition=100, WFInput=dict(Type="Variable", Variable=variable(ref)))
    return group


def otherwise(group, message):
    action("conditional", GroupingIdentifier=group, WFControlFlowMode=1)
    action("notification", WFNotificationActionBody=message)
    action("conditional", GroupingIdentifier=group, WFControlFlowMode=2)


# A third-party launcher must never be able to redirect Health samples.
url = action("text.match", "Matches", text=text(dict(Type="ExtensionInput")),
             WFMatchTextPattern=r"\Ahttps://mirrxor\.com/api/shortcut/push\?token=[A-Za-z0-9_-]{43}\z",
             WFMatchTextCaseSensitive=True)
valid = condition(url)


def collect(label):
    predicates = [
        dict(Property="Type", Bounded=True, Removable=False, Operator=4,
             Values=dict(Enumeration=state("WFStringSubstitutableState", label))),
        # In the last hour (NSCalendarUnitHour = 32).
        dict(Property="Start Date", Bounded=True, Removable=False, Operator=1001,
             Values=dict(Number="1", Unit=32)),
    ]
    samples = action("filter.health.quantity", "Health Samples",
                     WFContentItemFilter=state("WFContentPredicateTableTemplate", dict(
                         WFActionParameterFilterPrefix=1, WFContentPredicateBoundedDate=False,
                         WFActionParameterFilterTemplates=predicates)),
                     WFContentItemSortProperty="Start Date", WFContentItemSortOrder="Latest First",
                     WFContentItemLimitEnabled=True, WFContentItemLimitNumber=200)
    group = identifier()
    action("repeat.each", GroupingIdentifier=group, WFControlFlowMode=0, WFInput=variable(samples))
    fields = []
    for key in ("Start Date", "End Date", "Value", "Unit", "Source"):
        ref = action("properties.health.quantity", key, WFContentItemPropertyName=key,
                     WFInput=variable(dict(Type="Variable", VariableName="Repeat Item")))
        if key.endswith("Date"):
            ref = action("format.date", "Formatted Date", WFDate=variable(ref),
                         WFDateFormatStyle="Custom", WFDateFormat="yyyy-MM-dd'T'HH:mm:ss.SSSXXXXX")
        fields.append(ref)
    action("gettext", "Text", WFTextActionText=text(*fields))
    rows = action("repeat.each", "Repeat Results", GroupingIdentifier=group, WFControlFlowMode=2)
    return action("text.combine", "Combined Text", text=variable(rows), WFTextSeparator="New Lines")


heart = collect("Heart Rate")
found = condition(heart)
oxygen = collect("Blood Oxygen")
phone_now = action("date", "Date", WFDateActionMode="Current Date")
phone_time = action("format.date", "Formatted Date", WFDate=variable(phone_now),
                    WFDateFormatStyle="Custom", WFDateFormat="yyyy-MM-dd'T'HH:mm:ss.SSSXXXXX")
headers = [dict(WFItemType=0, WFKey=state("WFTextTokenString", dict(string="X-MirrXor-Phone-Time")),
                WFValue=text(phone_time))]
items = [dict(WFItemType=0, WFKey=state("WFTextTokenString", dict(string=key)),
              WFValue=text(value))
         for key, value in (("samples", heart), ("oxygen", oxygen), ("phoneTime", phone_time))]
response = action("downloadurl", "Contents of URL", WFURL=text(url), WFHTTPMethod="POST",
                  ShowHeaders=True,
                  WFHeaders=state("WFDictionaryFieldValue",
                                  dict(WFDictionaryFieldValueItems=headers)),
                  WFHTTPBodyType="JSON",
                  WFJSONValues=state("WFDictionaryFieldValue",
                                     dict(WFDictionaryFieldValueItems=items)))
accepted = action("getvalueforkey", "Dictionary Value", WFInput=variable(response),
                  WFDictionaryKey="accepted", WFGetDictionaryValueType="Value")
success = condition(accepted)
action("notification", WFNotificationActionBody="MirrXor received your Apple Watch readings.")
otherwise(success, "Please open a new MirrXor code and try again.")
otherwise(found, "No recent heart rate readings. Check Health access and try again.")
otherwise(valid, "Scan the Apple Watch code at mirrxor.com to start.")

workflow = dict(WFWorkflowName="MirrXor Watch Sync", WFWorkflowActions=actions,
                WFWorkflowInputContentItemClasses=["WFStringContentItem"],
                WFWorkflowTypes=[], WFWorkflowHasShortcutInputVariables=True,
                WFWorkflowMinimumClientVersion=900, WFWorkflowMinimumClientVersionString="900",
                WFWorkflowIcon=dict(WFWorkflowIconStartColor=4282601983,
                                    WFWorkflowIconGlyphNumber=61440))
path = Path(__file__).resolve().parent / "MirrXor-Watch-Sync.unsigned.shortcut"
path.write_bytes(plistlib.dumps(workflow, fmt=plistlib.FMT_BINARY))
assert plistlib.loads(path.read_bytes()) == workflow
