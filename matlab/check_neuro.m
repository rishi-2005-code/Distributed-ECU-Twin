function check_neuro(csvPath,reportPath)
% Independent minute accounting and Simulink storage replay for the default case.
D=readtable(csvPath);
assert(height(D)==1440 && isequal(D.minute,(0:1439)'),'Expected a complete simulated day');
reference=jsondecode(fileread(reportPath));
E=reference.energy;
capacity=reference.config.capacity;
soc=zeros(1441,1);
soc(1)=capacity/2;
flow=zeros(1440,1);
grid=zeros(1440,1);
for k=1:1440
    t=D.minute(k);
    solar=reference.config.pv*max(0,sin(pi*(t-360)/720))*.97*.96;
    surplus=solar-D.kw(k);
    charge=max(0,min([6 surplus (.9*capacity-soc(k))*60/.95]));
    discharge=double(D.peak(k))*max(0,min([6 -surplus (soc(k)-.1*capacity)*60*.95]));
    grid(k)=max(0,-surplus-discharge);
    flow(k)=(charge*.95-discharge/.95)/60;
    soc(k+1)=soc(k)+flow(k);
end
assert(abs(sum(grid)/60-E.grid)<.001,'Grid demand differs');
assert(abs(sum(grid.*(6+6*D.peak))/60-E.cost)<.001,'Electricity bill differs');
assert(abs(soc(end)-E.final_kwh)<.001,'Final charge differs');
assert(min(soc)>=.1*capacity-1e-8 && max(soc)<=.9*capacity+1e-8);
model='NeuroTwinStorageReplay';
load_system('simulink');
new_system(model);
guard=onCleanup(@()close_system(model,0));
set_param(model,'SolverType','Fixed-step','Solver','FixedStepDiscrete','FixedStep','1',...
    'StopTime','1440','ReturnWorkspaceOutputs','on');
wk=get_param(model,'ModelWorkspace');
assignin(wk,'net_kwh',[(0:1440)' [flow;0]]);
add_block('simulink/Sources/From Workspace',[model '/Energy per minute'], ...
    'VariableName','net_kwh','SampleTime','1','Interpolate','off', ...
    'OutputAfterFinalValue','Holding final value','Position',[30 90 190 125]);
add_block('simulink/Discrete/Discrete-Time Integrator',[model '/Stored kWh'], ...
    'SampleTime','1','InitialCondition',num2str(soc(1)), 'Position',[285 77 380 140]);
add_block('simulink/Sinks/To Workspace',[model '/Log'], ...
    'VariableName','battery','SaveFormat','Timeseries','Position',[485 90 580 125]);
add_line(model,'Energy per minute/1','Stored kWh/1');
add_line(model,'Stored kWh/1','Log/1');
out=sim(model);
ts=out.get('battery');
assert(numel(ts.Data)==numel(soc) && max(abs(ts.Data(:)-soc))<1e-6,'Charge trajectory differs');
save_system(model,fullfile(pwd,'build',[model '.slx']));
end
