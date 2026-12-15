"""Japanese character classification and adjacent-line context."""

OLD_FORMS = dict(zip('掴噛頬嘘剥填鴎掻屏祷蝋唖叱痩撹麹鹸繍蒋醤蝉槙溌涜騨顛挟挿繋侠頚麺屡蛍渇祢迩箪',
                     '摑嚙頰噓剝塡鷗搔屛禱蠟啞𠮟瘦攪麴鹼繡蔣醬蟬槇潑瀆驒顚挾插繫俠頸麵屢螢渴禰邇簞'))

LINE_SHAPED = set('一「」『』[]\\|―ー-−—')

def is_katakana(ch):
    return bool(ch) and ('ァ' <= ch <= 'ヺ' or ch == 'ー')

def script(ch):
    if is_katakana(ch):
        return 'カタカナ'
    if 'ぁ' <= ch <= 'ゖ':
        return 'ひらがな'
    if '一' <= ch <= '鿿':
        return '漢字'
    return ''

def line_shaped(item):
    return bool(set(item['ndl']) <= LINE_SHAPED and item['ndl']) or bool(set(item['yomitoku']) <= LINE_SHAPED and item['yomitoku'])

def neighbours(lines, index):
    # Text of the previous and next line on the same page ('' at page edges).
    page = lines[index]['page']
    prev = lines[index - 1]['text'] if index > 0 and lines[index - 1]['page'] == page else ''
    nxt = lines[index + 1]['text'] if index + 1 < len(lines) and lines[index + 1]['page'] == page else ''
    return prev, nxt
