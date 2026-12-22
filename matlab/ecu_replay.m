function result = ecu_replay(path, showPlots)
% Replay a gateway CSV with a nominal, open-loop motor and generator in SI units.
% A missing pair breaks the trajectory. Reinitialize at the next valid sample.
if nargin < 2, showPlots = true; end
D = readtable(path);
required = {'ms','seq','rpm','temp_c','valid','bus_v','bus_a','load_ohm','fan','duty'};
assert(all(ismember(required,D.Properties.VariableNames)), 'Invalid ECU file');
assert(height(D)>1 && all(diff(D.ms)>0), 'Monotonic samples required');
n = height(D);
prediction = nan(n,3);
ta = min(35,max(15,D.temp_c(1)));
for k=1:n
    if ~D.valid(k), continue; end
    j=k-1;
    if k==1 || ~D.valid(j) || mod(D.seq(k)-D.seq(j),256)~=1 || D.ms(k)-D.ms(j)>16
        x = [max(0,D.bus_a(k)/max(.1,D.duty(k))); D.rpm(k)*pi/30; D.temp_c(k); D.fan(k)];
        continue
    end
    drive = D.duty(j)*D.bus_v(j);
    loadR = D.load_ohm(j);
    fan = D.fan(j);
    h = (D.ms(k)-D.ms(j))/10000;
    for step=1:10
        a = rates(x,drive,loadR,fan,ta);
        b = rates(x+h*a/2,drive,loadR,fan,ta);
        c = rates(x+h*b/2,drive,loadR,fan,ta);
        d = rates(x+h*c,drive,loadR,fan,ta);
        x = x+h*(a+2*b+2*c+d)/6;
        x(1:2) = max(x(1:2),0);
    end
    prediction(k,:) = [x(2)*30/pi, x(1)*D.duty(j), x(3)];
end
result=table((D.ms-D.ms(1))/1000,D.rpm,prediction(:,1),D.bus_a,prediction(:,2), ...
    D.temp_c,prediction(:,3),D.rpm-prediction(:,1), ...
    'VariableNames',{'s','rpm','twin_rpm','amp','twin_amp','temp','twin_temp','speedResidual'});
if showPlots
    figure('Name','NeuroTwin Industrial Intelligence replay');
    tiledlayout(3,1);
    units={'Shaft speed (rpm)','Bus current (A)','Temperature (deg C)'};
    obs=[D.rpm D.bus_a D.temp_c];
    obs(D.valid==0,:)=nan;
    for j=1:3
        nexttile;
        plot(result.s,obs(:,j),result.s,prediction(:,j),'--');
        grid on; ylabel(units{j}); legend('Telemetry','Nominal model','Location','best');
    end
    xlabel('Time (s)');
end
end

function dx = rates(x,v,r,fan,ta)
i=x(1); w=x(2); t=x(3); f=x(4);
di=(v-1.4*i-0.032*w)/0.010;
if i<=0 && di<0, di=0; end
dw=(.032*i-(.00012+.026^2/(1+r))*w)/.00024;
dt=(1.4*i^2+.35*.00012*w^2-(.17+.65*f)*(t-ta))/8;
dx=[di;dw;dt;(fan-f)/.162];
end
