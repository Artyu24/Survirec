""" Shared recordings list: folders, alphabetical order, cut and paste, the list shown in the chat. """
# Imports
from stewbeet import Mem, write_versioned_function

from .common import Storages, info, run, say, text
from .core import SORT_ORDER

# Constants
KEY_BASE: int = len(SORT_ORDER) + 1
""" A sort key packs character ranks in this base, 0 standing for "no character" so a shorter name comes first. """

CHARACTERS_PER_KEY_PART: int = 5
""" Characters packed in one integer of a sort key: KEY_BASE ** 5 stays below 2 ** 31. """

KEY_PARTS: int = 7
""" Integers of a sort key: 7 x 5 = 35 characters, names have 32 at most. """

PAGE_SIZE: int = 10
""" Folders and recordings shown per page of the list. """

MAX_FOLDER_DEPTH: int = 32
""" Folders walked up at most from a folder to the root. """


def main() -> None:
	ns: str = Mem.ctx.project_id
	version: str = Mem.ctx.project_version
	functions: str = f"{ns}:v{version}"
	api: str = f"{ns}:v{version.split('.')[0]}"
	storage: Storages = Storages(ns)
	call: str = storage.call
	sorting: str = storage.sorting
	listing: str = storage.listing
	library: str = f"{ns}:library"

	## Alphabetical order: names turned into sort keys, lists kept sorted when an entry goes in
	write_versioned_function("sort/compute_key", f"""
# {storage.name_check} text (a valid name) -> {sorting} entry.sort_key, compared part by part with sort/is_before
data modify storage {sorting} entry.sort_key set value []
execute store result score #name_length {ns}.data run data get storage {storage.name_check} text
scoreboard players set #character_index {ns}.data 0
scoreboard players set #key_part {ns}.data 0
function {functions}/sort/add_next_character
""")
	write_versioned_function("sort/add_next_character", f"""
scoreboard players set #character_rank {ns}.data 0
execute if score #character_index {ns}.data < #name_length {ns}.data run function {functions}/name/read_character
scoreboard players operation #key_part {ns}.data *= #{KEY_BASE} {ns}.data
scoreboard players operation #key_part {ns}.data += #character_rank {ns}.data
scoreboard players add #character_index {ns}.data 1
scoreboard players operation #part_position {ns}.data = #character_index {ns}.data
scoreboard players operation #part_position {ns}.data %= #{CHARACTERS_PER_KEY_PART} {ns}.data
execute if score #part_position {ns}.data matches 0 run function {functions}/sort/store_key_part
execute if score #character_index {ns}.data matches ..{KEY_PARTS * CHARACTERS_PER_KEY_PART - 1} run function {functions}/sort/add_next_character
""")
	write_versioned_function("sort/store_key_part", f"""
data modify storage {sorting} entry.sort_key append value 0
execute store result storage {sorting} entry.sort_key[-1] int 1 run scoreboard players get #key_part {ns}.data
scoreboard players set #key_part {ns}.data 0
""")

	compare_parts: str = ""
	for part in range(KEY_PARTS):
		compare_parts += f"""execute store result score #new_key_part {ns}.data run data get storage {sorting} entry.sort_key[{part}]
execute store result score #listed_key_part {ns}.data run data get storage {sorting} listed_key[{part}]
execute if score #new_key_part {ns}.data < #listed_key_part {ns}.data run return 1
execute if score #new_key_part {ns}.data > #listed_key_part {ns}.data run return 0
"""
	write_versioned_function("sort/is_before", f"""
# 1 when {sorting} entry comes before {sorting} listed_key
{compare_parts}return 0
""")

	write_versioned_function("sort/insert", f"""
# {sorting} entry goes into {library} $(list), which stays in alphabetical order
$execute store result score #list_length {ns}.data run data get storage {library} $(list)
scoreboard players set #insert_index {ns}.data 0
$data modify storage {sorting} cursor set value {{list:"$(list)",index:0}}
function {functions}/sort/find_insert_index
execute store result storage {sorting} cursor.index int 1 run scoreboard players get #insert_index {ns}.data
function {functions}/sort/insert_at with storage {sorting} cursor
""")
	write_versioned_function("sort/find_insert_index", f"""
execute if score #insert_index {ns}.data >= #list_length {ns}.data run return 0
execute store result storage {sorting} cursor.index int 1 run scoreboard players get #insert_index {ns}.data
data remove storage {sorting} listed_key
function {functions}/sort/read_listed_key with storage {sorting} cursor
execute if function {functions}/sort/is_before run return 0
scoreboard players add #insert_index {ns}.data 1
function {functions}/sort/find_insert_index
""")
	write_versioned_function("sort/read_listed_key", f"$data modify storage {sorting} listed_key set from storage {library} $(list)[$(index)].sort_key")
	write_versioned_function("sort/insert_at", f"$data modify storage {library} $(list) insert $(index) from storage {sorting} entry")

	## Recordings
	write_versioned_function("library/insert_recording", f"""
# {sorting} entry = {{name,folder,author,player_id}}
data modify storage {storage.name_check} text set from storage {sorting} entry.name
function {functions}/sort/compute_key
function {functions}/sort/insert {{list:"names"}}
""")

	reader: str = f"@e[type=minecraft:item_display,tag={ns}.author_reader,distance=..1,limit=1]"
	write_versioned_function("library/read_author", f"""
# the name of the player, from a head the loot table fills with their profile
summon minecraft:item_display ~ ~ ~ {{Tags:["{ns}.author_reader"]}}
loot replace entity {reader} contents loot {ns}:player_head
data modify storage {sorting} entry.author set from entity {reader} item.components."minecraft:profile".name
kill {reader}
""")

	write_versioned_function("library/start_sorting", f"""
# worlds from before 1.5.0: the recordings are put in alphabetical order, at the root
data modify storage {library} unsorted_names set from storage {library} names
data modify storage {library} names set value []
""")
	write_versioned_function("library/sort_existing_batch", f"""
# {PAGE_SIZE} recordings per tick, so a long list stays below the command limit of a tick
scoreboard players set #sorted_this_tick {ns}.data 0
execute if data storage {library} unsorted_names[0] run function {functions}/library/sort_next_existing
execute if data storage {library} unsorted_names[0] run return run schedule function {functions}/library/sort_existing_batch 1t
data remove storage {library} unsorted_names
data modify storage {library} has_sorted_lists set value 1b
""")
	write_versioned_function("library/sort_next_existing", f"""
data modify storage {sorting} entry set from storage {library} unsorted_names[0]
execute unless data storage {sorting} entry.folder run data modify storage {sorting} entry.folder set value 0
execute unless data storage {sorting} entry.author run data modify storage {sorting} entry.author set value ""
function {functions}/library/insert_recording
data remove storage {library} unsorted_names[0]
scoreboard players add #sorted_this_tick {ns}.data 1
execute if score #sorted_this_tick {ns}.data matches ..{PAGE_SIZE - 1} if data storage {library} unsorted_names[0] run function {functions}/library/sort_next_existing
""")

	## Names are unique in the world: a recording cannot take the name of a saved one or of one in progress
	write_versioned_function("library/check_name_in_use", f"""
data modify storage {storage.name_check} in_use set value {{}}
data modify storage {storage.name_check} in_use.name set from storage {call} options.name
execute store result storage {storage.name_check} in_use.player_id int 1 run scoreboard players get @s {ns}.player_id
function {functions}/library/compare_name_in_use with storage {storage.name_check} in_use
""")
	write_versioned_function("library/compare_name_in_use", f'$execute if data storage {ns}:in_progress players.p$(player_id).meta{{name:"$(name)"}} run scoreboard players set #is_name_in_use {ns}.data 1')
	write_versioned_function("library/report_taken_name", "$" + say(
		text("Le nom ", "red"), text("$(name)", "gold"), text(" est déjà pris : choisis-en un autre ou ", "red"),
		run("[🗑 Supprimer l'ancien]", f'/function #{api}/forget {{with:{{name:"$(name)"}}}}', "red", "Supprimer (appuie sur Entrée pour confirmer)", extra="bold:true", action="suggest_command"),
	))
	write_versioned_function("library/report_name_in_use", "$" + say(
		text("Le nom ", "red"), text("$(name)", "gold"), text(" est déjà utilisé par un enregistrement en cours.", "red"),
	))

	## Folders: an id, a name and the id of the parent (0 = root)
	write_versioned_function("folder/check_name_free", f"""
# #is_folder_name_taken 1 when another folder than $(id) of the parent $(parent) has that name
scoreboard players set #is_folder_name_taken {ns}.data 0
$execute if data storage {library} folders[{{parent:$(parent),name:"$(name)"}}] unless data storage {library} folders[{{parent:$(parent),name:"$(name)",id:$(id)}}] run scoreboard players set #is_folder_name_taken {ns}.data 1
""")
	write_versioned_function("folder/report_taken_name", "$" + say(text("Il y a déjà un dossier ", "red"), text("$(name)", "gold"), text(" à cet endroit.", "red")))
	missing_folder: str = info("Ce dossier n'existe plus.", "red")

	write_versioned_function("folder/find_ancestors", f"""
# {listing} ancestors: the folder $(folder) and its parents, root side first. path: their names as text components
data modify storage {listing} ancestors set value []
data modify storage {listing} path set value []
$data modify storage {listing} step set value {{id:$(folder)}}
scoreboard players set #folder_depth {ns}.data 0
execute unless data storage {listing} step{{id:0}} run function {functions}/folder/add_ancestor with storage {listing} step
""")
	write_versioned_function("folder/add_ancestor", f"""
$data modify storage {listing} ancestors insert 0 from storage {library} folders[{{id:$(id)}}]
data modify storage {listing} path insert 0 value {{text:""}}
$data modify storage {listing} path[0].text set from storage {library} folders[{{id:$(id)}}].name
$execute store result storage {listing} step.id int 1 run data get storage {library} folders[{{id:$(id)}}].parent
scoreboard players add #folder_depth {ns}.data 1
execute if score #folder_depth {ns}.data matches ..{MAX_FOLDER_DEPTH - 1} unless data storage {listing} step{{id:0}} run function {functions}/folder/add_ancestor with storage {listing} step
""")

	write_versioned_function("folder/create", f"""
$execute unless data storage {call} options{{parent:0}} unless data storage {library} folders[{{id:$(parent)}}] run return run {missing_folder}
$function {functions}/folder/check_name_free {{parent:$(parent),name:"$(name)",id:0}}
execute if score #is_folder_name_taken {ns}.data matches 1 run return run function {functions}/folder/report_taken_name with storage {call} options
scoreboard players add #next_folder_id {ns}.data 1
data modify storage {sorting} entry set value {{}}
execute store result storage {sorting} entry.id int 1 run scoreboard players get #next_folder_id {ns}.data
data modify storage {sorting} entry.name set from storage {call} options.name
data modify storage {sorting} entry.parent set from storage {call} options.parent
data modify storage {storage.name_check} text set from storage {call} options.name
function {functions}/sort/compute_key
function {functions}/sort/insert {{list:"folders"}}
${say(text("📁 Dossier ", "green"), text("$(name)", "gold"), text(" créé.", "green"))}
$function {functions}/library/browse {{folder:$(parent),page:1}}
""")

	parent_of_folder: str = f"$execute store result storage {call} options.parent int 1 run data get storage {library} folders[{{id:$(folder)}}].parent"
	write_versioned_function("folder/rename", f"""
$execute unless data storage {library} folders[{{id:$(folder)}}] run return run {missing_folder}
{parent_of_folder}
function {functions}/folder/rename_in_parent with storage {call} options
""")
	write_versioned_function("folder/rename_in_parent", f"""
$function {functions}/folder/check_name_free {{parent:$(parent),name:"$(name)",id:$(folder)}}
execute if score #is_folder_name_taken {ns}.data matches 1 run return run function {functions}/folder/report_taken_name with storage {call} options
$data modify storage {sorting} entry set from storage {library} folders[{{id:$(folder)}}]
$data remove storage {library} folders[{{id:$(folder)}}]
data modify storage {sorting} entry.name set from storage {call} options.name
data modify storage {storage.name_check} text set from storage {call} options.name
function {functions}/sort/compute_key
function {functions}/sort/insert {{list:"folders"}}
${say(text("📁 Dossier renommé en ", "green"), text("$(name)", "gold"), text(".", "green"))}
$function {functions}/library/browse {{folder:$(parent),page:1}}
""")

	write_versioned_function("folder/delete", f"""
$execute unless data storage {library} folders[{{id:$(folder)}}] run return run {missing_folder}
{parent_of_folder}
function {functions}/folder/delete_into_parent with storage {call} options
""")
	write_versioned_function("folder/delete_into_parent", f"""
# its content goes up into its parent, unless one of its folders has the name of a folder already there
scoreboard players set #is_folder_name_taken {ns}.data 0
data modify storage {listing} children set value []
$data modify storage {listing} children append from storage {library} folders[{{parent:$(folder)}}]
execute if data storage {listing} children[0] run function {functions}/folder/check_next_child
execute if score #is_folder_name_taken {ns}.data matches 1 run return run {info("Un de ses dossiers porte le nom d'un dossier déjà présent au-dessus : renomme-le d'abord.", "red")}
$data modify storage {library} folders[{{parent:$(folder)}}].parent set value $(parent)
$data modify storage {library} names[{{folder:$(folder)}}].folder set value $(parent)
$data remove storage {library} folders[{{id:$(folder)}}]
{info("📁 Dossier supprimé, son contenu est remonté d'un niveau.")}
$function {functions}/library/browse {{folder:$(parent),page:1}}
""")
	write_versioned_function("folder/check_next_child", f"""
data modify storage {listing} child set value {{}}
data modify storage {listing} child.parent set from storage {call} options.parent
data modify storage {listing} child.name set from storage {listing} children[0].name
data modify storage {listing} child.id set from storage {listing} children[0].id
function {functions}/folder/check_name_free with storage {listing} child
data remove storage {listing} children[0]
execute if score #is_folder_name_taken {ns}.data matches 0 if data storage {listing} children[0] run function {functions}/folder/check_next_child
""")

	## Cut and paste, one clipboard per player
	write_versioned_function("library/cut", f"""
execute unless entity @s[type=minecraft:player] run return fail
execute unless score @s {ns}.player_id matches 1.. run function {functions}/player/new_id
execute store result storage {call} options.player_id int 1 run scoreboard players get @s {ns}.player_id
execute unless data storage {call} options{{name:""}} run return run function {functions}/library/cut_recording with storage {call} options
execute unless data storage {call} options{{folder:0}} run return run function {functions}/library/cut_folder with storage {call} options
{info("cut demande name (un enregistrement) ou folder (un dossier).", "red")}
""")
	cut_done: str = say(text("✂ ", "gold"), text("$(name)", "gold"), text(" coupé : ouvre le dossier voulu et clique sur ", "green"), text("[📥 Coller ici]", "aqua"), text(".", "green"))
	write_versioned_function("library/cut_recording", f"""
$execute unless data storage {library} recordings.$(name) run return run {say(text("Aucun enregistrement nommé ", "red"), text("$(name)", "gold"), text(".", "red"))}
$data modify storage {library} clipboards.p$(player_id) set value {{name:"$(name)"}}
${cut_done}
$execute store result storage {call} options.folder int 1 run data get storage {library} names[{{name:"$(name)"}}].folder
data modify storage {call} options.page set value 1
function {functions}/library/browse with storage {call} options
""")
	write_versioned_function("library/cut_folder", f"""
$execute unless data storage {library} folders[{{id:$(folder)}}] run return run {missing_folder}
$data modify storage {library} clipboards.p$(player_id) set value {{folder:$(folder)}}
$data modify storage {library} clipboards.p$(player_id).name set from storage {library} folders[{{id:$(folder)}}].name
$data modify storage {call} options.name set from storage {library} folders[{{id:$(folder)}}].name
function {functions}/library/report_cut with storage {call} options
$execute store result storage {call} options.folder int 1 run data get storage {library} folders[{{id:$(folder)}}].parent
data modify storage {call} options.page set value 1
function {functions}/library/browse with storage {call} options
""")
	write_versioned_function("library/report_cut", "$" + cut_done)

	write_versioned_function("library/paste", f"""
execute unless entity @s[type=minecraft:player] run return fail
execute store result storage {call} options.player_id int 1 run scoreboard players get @s {ns}.player_id
function {functions}/library/paste_clipboard with storage {call} options
""")
	write_versioned_function("library/paste_clipboard", f"""
$execute unless data storage {library} clipboards.p$(player_id) run return run {info("Rien à coller : coupe d'abord un enregistrement ou un dossier avec [✂].", "red")}
$execute unless data storage {call} options{{to:0}} unless data storage {library} folders[{{id:$(to)}}] run return run {missing_folder}
$data modify storage {call} clipboard set from storage {library} clipboards.p$(player_id)
data modify storage {call} clipboard.to set from storage {call} options.to
scoreboard players set #is_pasted {ns}.data 0
execute if data storage {call} clipboard.folder run function {functions}/library/paste_folder with storage {call} clipboard
execute unless data storage {call} clipboard.folder run function {functions}/library/paste_recording with storage {call} clipboard
execute if score #is_pasted {ns}.data matches 0 run return fail
$data remove storage {library} clipboards.p$(player_id)
$function {functions}/library/browse {{folder:$(to),page:1}}
""")
	write_versioned_function("library/paste_recording", f"""
$execute unless data storage {library} names[{{name:"$(name)"}}] run return run {say(text("Aucun enregistrement nommé ", "red"), text("$(name)", "gold"), text(".", "red"))}
$data modify storage {library} names[{{name:"$(name)"}}].folder set value $(to)
scoreboard players set #is_pasted {ns}.data 1
""")
	write_versioned_function("library/paste_folder", f"""
$execute unless data storage {library} folders[{{id:$(folder)}}] run return run {missing_folder}
# a folder never goes into itself nor into one of its own folders
$function {functions}/folder/find_ancestors {{folder:$(to)}}
$execute if data storage {listing} ancestors[{{id:$(folder)}}] run return run {info("Un dossier ne peut pas aller dans lui-même ni dans un de ses dossiers.", "red")}
$function {functions}/folder/check_name_free {{parent:$(to),name:"$(name)",id:$(folder)}}
execute if score #is_folder_name_taken {ns}.data matches 1 run return run function {functions}/folder/report_taken_name with storage {call} clipboard
$data modify storage {library} folders[{{id:$(folder)}}].parent set value $(to)
scoreboard players set #is_pasted {ns}.data 1
""")

	## The list in the chat: folders then recordings of one folder, both in alphabetical order, by pages
	def browse(folder: str, page: str) -> str:
		return f"/function #{api}/browse {{with:{{folder:{folder},page:{page}}}}}"

	write_versioned_function("library/browse_root", f"function {functions}/library/browse {{folder:0,page:1}}")
	write_versioned_function("library/browse", f"""
execute unless entity @s[type=minecraft:player] run return fail
$data modify storage {listing} view set value {{folder:$(folder)}}
$execute unless data storage {listing} view{{folder:0}} unless data storage {library} folders[{{id:$(folder)}}] run return run {missing_folder}
$execute store result storage {listing} view.parent int 1 run data get storage {library} folders[{{id:$(folder)}}].parent
data modify storage {listing} entries set value []
$data modify storage {listing} entries append from storage {library} folders[{{parent:$(folder)}}]
$data modify storage {listing} entries append from storage {library} names[{{folder:$(folder)}}]
execute store result score #entry_count {ns}.data if data storage {listing} entries[]
scoreboard players operation #page_count {ns}.data = #entry_count {ns}.data
scoreboard players add #page_count {ns}.data {PAGE_SIZE - 1}
scoreboard players operation #page_count {ns}.data /= #{PAGE_SIZE} {ns}.data
execute if score #page_count {ns}.data matches ..0 run scoreboard players set #page_count {ns}.data 1
scoreboard players set #page {ns}.data 1
$scoreboard players set #page {ns}.data $(page)
execute if score #page {ns}.data > #page_count {ns}.data run scoreboard players operation #page {ns}.data = #page_count {ns}.data
execute if score #page {ns}.data matches ..0 run scoreboard players set #page {ns}.data 1
function {functions}/library/store_pages
data remove storage {listing} clipboard
execute if score @s {ns}.player_id matches 1.. run function {functions}/library/read_clipboard
function {functions}/folder/find_ancestors with storage {listing} view
function {functions}/library/show_header with storage {listing} view
scoreboard players operation #entries_to_skip {ns}.data = #page {ns}.data
scoreboard players remove #entries_to_skip {ns}.data 1
scoreboard players operation #entries_to_skip {ns}.data *= #{PAGE_SIZE} {ns}.data
execute if score #entries_to_skip {ns}.data matches 1.. run function {functions}/library/skip_entries
scoreboard players set #shown_entries {ns}.data 0
execute if data storage {listing} entries[0] run function {functions}/library/show_next_entry
execute if score #entry_count {ns}.data matches 0 run tellraw @s {text("   Vide pour l'instant.", "gray")}
execute if score #page_count {ns}.data matches 2.. run function {functions}/library/show_pager with storage {listing} view
""")
	write_versioned_function("library/store_pages", f"""
execute store result storage {listing} view.page int 1 run scoreboard players get #page {ns}.data
execute store result storage {listing} view.page_count int 1 run scoreboard players get #page_count {ns}.data
execute store result storage {listing} view.previous_page int 1 run scoreboard players remove #page {ns}.data 1
execute store result storage {listing} view.next_page int 1 run scoreboard players add #page {ns}.data 2
scoreboard players remove #page {ns}.data 1
""")
	write_versioned_function("library/read_clipboard", f"""
execute store result storage {listing} view.player_id int 1 run scoreboard players get @s {ns}.player_id
function {functions}/library/copy_clipboard with storage {listing} view
data modify storage {listing} view.clipboard_name set from storage {listing} clipboard.name
""")
	write_versioned_function("library/copy_clipboard", f"$data modify storage {listing} clipboard set from storage {library} clipboards.p$(player_id)")

	new_folder: str = run("[+ Dossier]", f'/function #{api}/folder_create {{with:{{name:"",parent:$(folder)}}}}', "green", "Crée un dossier ici : écris son nom entre les guillemets", extra="bold:true", action="suggest_command")
	back: str = run("[⬆ Retour]", browse("$(parent)", "1"), "yellow", "Dossier parent", extra="bold:true")
	path: str = f'{{storage:"{listing}",nbt:"path[]",interpret:true,color:"gold",separator:{text(" > ", "gray")}}}'
	write_versioned_function("library/show_header", f"""
tellraw @s {text("══ Enregistrements ══", "gold")}
execute unless data storage {listing} ancestors[0] run tellraw @s [{text("📁 Racine", "gold")}]
execute if data storage {listing} ancestors[0] run tellraw @s [{text("📁 Racine", "gold")},{text(" > ", "gray")},{path}]
$execute if data storage {listing} view{{folder:0}} run tellraw @s [{text("   ")},{new_folder}]
$execute unless data storage {listing} view{{folder:0}} run tellraw @s [{text("   ")},{back},{text("  ")},{new_folder}]
execute if data storage {listing} view.clipboard_name run function {functions}/library/show_paste_button with storage {listing} view
""")
	write_versioned_function("library/show_paste_button", f"$tellraw @s [{text('   ')},{run('[📥 Coller ici : $(clipboard_name)]', f'/function #{api}/paste {{with:{{to:$(folder)}}}}', 'aqua', 'Range ici ce que tu as coupé', extra='bold:true')}]")

	write_versioned_function("library/skip_entries", f"""
data remove storage {listing} entries[0]
scoreboard players remove #entries_to_skip {ns}.data 1
execute if score #entries_to_skip {ns}.data matches 1.. if data storage {listing} entries[0] run function {functions}/library/skip_entries
""")
	write_versioned_function("library/show_next_entry", f"""
# a folder entry has an id
execute if data storage {listing} entries[0].id run function {functions}/library/show_folder with storage {listing} entries[0]
execute unless data storage {listing} entries[0].id run function {functions}/library/show_recording
data remove storage {listing} entries[0]
scoreboard players add #shown_entries {ns}.data 1
execute if score #shown_entries {ns}.data matches ..{PAGE_SIZE - 1} if data storage {listing} entries[0] run function {functions}/library/show_next_entry
""")

	def button(label: str, command: str, color: str, hover: str, action: str = "run_command") -> str:
		return run(label, command, color, hover, extra="bold:true", action=action)
	cut_hover: str = "Couper, puis [📥 Coller ici] dans le dossier voulu"
	folder_count: str = f'{{score:{{name:"#folder_entry_count",objective:"{ns}.data"}},color:"gray"}}'
	write_versioned_function("library/show_folder", f"""
$execute store result score #folder_entry_count {ns}.data if data storage {library} folders[{{parent:$(id)}}]
$execute store result score #folder_recording_count {ns}.data if data storage {library} names[{{folder:$(id)}}]
scoreboard players operation #folder_entry_count {ns}.data += #folder_recording_count {ns}.data
$tellraw @s [{",".join((
	text("   📁 ", "gold"), button("$(name)", browse("$(id)", "1"), "gold", "Ouvrir"), text(" (", "gray"), folder_count, text(")   ", "gray"),
	button("[✂]", f"/function #{api}/cut {{with:{{folder:$(id)}}}}", "yellow", cut_hover), text("  "),
	button("[✏]", f'/function #{api}/folder_rename {{with:{{folder:$(id),name:"$(name)"}}}}', "aqua", "Renommer : change le nom entre les guillemets", "suggest_command"), text("  "),
	button("[🗑]", f"/function #{api}/folder_delete {{with:{{folder:$(id)}}}}", "red", "Supprimer le dossier, son contenu remonte d'un niveau (appuie sur Entrée pour confirmer)", "suggest_command"),
))}]
""")

	write_versioned_function("library/show_recording", f"""
data modify storage {listing} recording set from storage {listing} entries[0]
data modify storage {listing} recording.byline set value ""
execute unless data storage {listing} recording{{author:""}} run function {functions}/library/set_byline with storage {listing} recording
function {functions}/library/show_recording_line with storage {listing} recording
""")
	write_versioned_function("library/set_byline", f'$data modify storage {listing} recording.byline set value "  par $(author)"')

	def recording_button(label: str, entry: str, color: str, hover: str, action: str = "run_command") -> str:
		return button(label, f'/function #{api}/{entry} {{with:{{name:"$(name)"}}}}', color, hover, action)
	write_versioned_function("library/show_recording_line", f"""$tellraw @s [{",".join((
	text("   • ", "gray"), text("$(name)", "aqua", "bold:true"), text("$(byline)   ", "gray"),
	recording_button("[Jouer ici]", "play", "green", "Fait apparaître un mannequin à ta position"), text("  "),
	recording_button("[📋 Copier]", "export", "yellow", "Réaffiche les boutons de copie pour un command block"), text("  "),
	recording_button("[✂]", "cut", "yellow", cut_hover), text("  "),
	recording_button("[🗑]", "forget", "red", "Supprimer (appuie sur Entrée pour confirmer)", action="suggest_command"),
))}]""")

	page_text: str = text("   Page $(page)/$(page_count)  ", "gray")
	previous: str = button("[◀]", browse("$(folder)", "$(previous_page)"), "yellow", "Page précédente")
	following: str = button("[▶]", browse("$(folder)", "$(next_page)"), "yellow", "Page suivante")
	write_versioned_function("library/show_pager", f"""
$execute if score #page {ns}.data matches 1 run tellraw @s [{page_text},{following}]
$execute if score #page {ns}.data matches 2.. if score #page {ns}.data < #page_count {ns}.data run tellraw @s [{page_text},{previous},{text("  ")},{following}]
$execute if score #page {ns}.data matches 2.. if score #page {ns}.data = #page_count {ns}.data run tellraw @s [{page_text},{previous}]
""")
