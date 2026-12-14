# Runs inside the Unreal editor (execute_python). Set PASS and VISIBLE before running.
# Shows only the VISIBLE elements in game, saves the test level, and starts one MRQ render.
# Hiding + saving per pass is a stopgap for the render check; MRQ stencil layers or
# Movie Render Graph render layers are the likely route for the real template.
ELEMENTS = {'KS_Plate', 'KS_Logo', 'KS_Text'}
SEQ = '/Game/KurokoStills/Test/LS_StillsRenderCheck'
PRESET = '/Game/KurokoStills/Test/MRQ_StillPNGAlpha'

subsystem = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
if subsystem.is_rendering():
    raise RuntimeError('render already running')
q = subsystem.get_queue()
for j in list(q.get_jobs()):
    if j.get_editor_property('job_name').startswith('KS_'):
        q.delete_job(j)
if q.get_jobs():
    raise RuntimeError('queue has jobs this script did not make')
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    if a.get_actor_label() in ELEMENTS:
        a.set_actor_hidden_in_game(a.get_actor_label() not in VISIBLE)
if not unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level():
    raise RuntimeError('level save failed')
job = unreal.MoviePipelineEditorLibrary.create_job_from_sequence(q, unreal.load_asset(SEQ))
job.set_editor_property('job_name', 'KS_' + PASS)
job.set_configuration(unreal.load_asset(PRESET))
job.get_configuration().find_setting_by_class(unreal.MoviePipelineOutputSetting).set_editor_property(
    'file_name_format', 'ks_' + PASS + '_{frame_number}')
executor = subsystem.render_queue_with_executor(unreal.MoviePipelinePIEExecutor)
{'pass': PASS, 'started': executor is not None}
