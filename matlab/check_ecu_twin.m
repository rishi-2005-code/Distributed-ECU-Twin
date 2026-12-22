function check_ecu_twin(csvPath)
% Intended for a healthy, 1800 rpm simulation produced with the default seed.
data=ecu_replay(csvPath,false);
assert(abs(data.twin_rpm(end)-1800)<100);
assert(all(isfinite(data.twin_amp(2:end))));
folder=tempname;
mkdir(folder);
path=build_ecu_twin(csvPath,folder);
load_system(path);
guard=onCleanup(@()close_system('NeuroTwinIndustrialIntelligenceReplay',0));
out=sim('NeuroTwinIndustrialIntelligenceReplay');
states=out.get('states');
v=squeeze(states.Data);
assert(all(isfinite(v(:))) && size(v,2)==4);
assert(abs(v(end,2)*30/pi-data.twin_rpm(end))<20);
fprintf('Replay and Simulink final speed within 20 rpm.\n');
end
