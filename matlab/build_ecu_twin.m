function path = build_ecu_twin(csvPath,destination)
% Build an inspectable Simulink replay using standard blocks. Run from repo root.
if nargin<2, destination=fullfile(pwd,'build'); end
if ~isfolder(destination), mkdir(destination); end
model='NeuroTwinIndustrialIntelligenceReplay';
path=fullfile(destination,[model '.slx']);
assert(~isfile(path) && ~bdIsLoaded(model),'Choose an empty destination and close any existing model');
D=readtable(csvPath);
assert(height(D)>1 && all(D.valid==1) && all(diff(D.ms)==10) && ...
    all(mod(diff(D.seq),256)==1),'Use a continuous, valid 100 Hz desktop export');
assert(D.rpm(1)<15 && D.duty(1)==0, 'Start from rest');
time=(D.ms-D.ms(1))/1000;
ta=D.temp_c(1);
load_system('simulink');
new_system(model);
guard=onCleanup(@()close_system(model,0));
set_param(model,'SolverType','Fixed-step','Solver','ode4','FixedStep','0.001', ...
    'StopTime',num2str(time(end),16),'ReturnWorkspaceOutputs','on');
wk=get_param(model,'ModelWorkspace');
assignin(wk,'actuation',[time D.bus_v.*D.duty D.load_ohm D.fan]);
add_block('simulink/Sources/From Workspace',[model '/Commands'], ...
    'VariableName','actuation','Interpolate','off','SampleTime','0.01', ...
    'OutputAfterFinalValue','Holding final value', ...
    'Position',[35 70 175 105]);
% u = [applied voltage, load resistance, fan request, i, omega, temperature, airflow]
add_block('simulink/Signal Routing/Mux',[model '/Inputs'], ...
    'Inputs','5','Position',[260 60 265 375]);
add_line(model,'Commands/1','Inputs/1','autorouting','on');
names={'Armature','Shaft','Case temperature','Airflow'};
rates={'(u(1)-1.4*u(4)-0.032*u(5))/0.010', ...
    '(0.032*u(4)-(0.00012+0.000676/(u(2)+1))*u(5))/0.00024', ...
    sprintf('(1.4*u(4)^2+0.000042*u(5)^2-(0.17+0.65*u(7))*(u(6)-(%0.9g)))/8',ta), ...
    '(u(3)-u(7))/0.162'};
add_block('simulink/Signal Routing/Mux',[model '/States'], ...
    'Inputs','4','Position',[815 65 820 375]);
for k=1:4
    y=50+(k-1)*100;
    rate=['Rate ' num2str(k)];
    add_block('simulink/User-Defined Functions/Fcn',[model '/' rate], ...
        'Expr',rates{k},'Position',[345 y 485 y+40]);
    integrator=[model '/' names{k}];
    add_block('simulink/Continuous/Integrator',integrator,'Position',[585 y 630 y+40]);
    if k<=2
        set_param(integrator,'LimitOutput','on','LowerSaturationLimit','0','UpperSaturationLimit','inf');
    elseif k==3
        set_param(integrator,'InitialCondition',num2str(ta,12));
    end
    add_line(model,'Inputs/1',[rate '/1'],'autorouting','on');
    add_line(model,[rate '/1'],[names{k} '/1'],'autorouting','on');
    add_line(model,[names{k} '/1'],['States/' num2str(k)],'autorouting','on');
    add_line(model,[names{k} '/1'],['Inputs/' num2str(k+1)],'autorouting','on');
end
add_block('simulink/Sinks/Scope',[model '/Waveforms'],'Position',[925 150 980 200]);
add_block('simulink/Sinks/To Workspace',[model '/Log'],'VariableName','states', ...
    'SaveFormat','Timeseries','Position',[905 265 1000 300]);
add_line(model,'States/1','Waveforms/1','autorouting','on');
add_line(model,'States/1','Log/1','autorouting','on');
set_param(model,'SimulationCommand','update');
save_system(model,path);
end
